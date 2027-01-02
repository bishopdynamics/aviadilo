"""Bounded, coalescing provider queues; every adapter request must enter here."""

import asyncio
import random
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Any


class ProviderError(Exception):
    """An adapter-classified HTTP failure without response bodies or URLs."""

    def __init__(self, status: int, retry_after: str | None = None) -> None:
        super().__init__(f"Provider HTTP status {status}")
        self.status = status
        self.retry_after = retry_after


class QueueFull(Exception):
    """The shared provider queue is full; callers must shed demand."""


class ProviderBlocked(Exception):
    """Permanent provider failure; configuration/action is required before retry."""


@dataclass
class Bucket:
    interval: float
    limit: int | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    starts: deque[float] = field(default_factory=deque)
    next_start: float = 0
    cooldown: float = 0
    failures: int = 0
    blocked: bool = False
    state: str = "idle"
    concurrency: int = 1
    capacity: int = 0
    tokens: float = 0
    updated: float = 0
    failure_tolerance: int = 1
    in_flight: int = 0
    viewers: int = 0
    refreshing: bool = False
    refresh_after: float = 0
    changed: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass
class Job:
    task: asyncio.Task[Any]
    waiters: int = 0


class Scheduler:
    """Paced provider lanes, with optional bursts and shared NOAA scheduling.

    Cancellation never resets a consumed slot or cooldown. Coalescing keys must
    identify the complete request (including validators); adapters supply them.
    """

    def __init__(
        self,
        pacing: dict[str, Any],
        *,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
        max_pending: int = 128,
        history: dict[str, Bucket] | None = None,
        request_timeout: float = 60,
    ) -> None:
        self.clock, self.wall_clock, self.sleep, self.jitter = clock, wall_clock, sleep, jitter
        self.max_pending = max_pending
        self.request_timeout = request_timeout
        self.buckets = {
            "osm_standard": Bucket(max(1, pacing.get("osm_min_interval_s", 1))),
            "photos": Bucket(max(2, pacing.get("photo_min_interval_s", 2))),
            "adsb_fi": Bucket(max(2, pacing["adsb_fi_min_interval_s"])),
            "adsb_lol": Bucket(max(10, pacing["adsb_lol_min_interval_s"])),
            "nasa_firms": Bucket(max(10, pacing.get("nasa_firms_min_interval_s", 10))),
        }
        for name, ceiling in (("rainviewer", 50), ("noaa", 30), ("dwd", 10)):
            limit = max(1, min(ceiling, pacing[f"{name}_requests_per_minute"]))
            self.buckets[name] = Bucket(60 / limit, limit)
        for name, concurrency, capacity in (("rainviewer", 6, 40), ("noaa", 4, 30)):
            bucket = self.buckets[name]
            bucket.concurrency = concurrency
            bucket.capacity = min(capacity, bucket.limit or capacity)
            bucket.tokens = bucket.capacity
            bucket.updated = self.clock()
            bucket.failure_tolerance = 3
        osm = self.buckets["osm_standard"]
        osm.concurrency = 6
        osm.capacity = max(1, int(200 // osm.interval))
        osm.tokens = osm.capacity
        osm.updated = self.clock()
        osm.failure_tolerance = 3
        if history:
            for name, previous in history.items():
                current = self.buckets[name]
                # Copy history, never live locks/counters owned by a closing service.
                current.starts = previous.starts.copy()
                current.next_start = previous.next_start
                current.cooldown = previous.cooldown
                current.failures = previous.failures
                current.refresh_after = previous.refresh_after
                current.state = (
                    "idle" if previous.blocked or previous.state == "requesting" else previous.state
                )
                if current.capacity:
                    available = min(
                        previous.capacity,
                        previous.tokens
                        + max(0, self.clock() - previous.updated) / previous.interval,
                    )
                    consumed = previous.capacity - available
                    current.tokens = current.capacity - consumed
        self.jobs: dict[tuple[str, str], Job] = {}
        self.closed = False

    @staticmethod
    def bucket_name(provider: str) -> str:
        return {"noaa_mrms": "noaa", "noaa_ksox": "noaa", "dwd_icon_global": "dwd"}.get(
            provider, provider
        )

    async def request[T](
        self,
        provider: str,
        key: str,
        producer: Callable[[], Awaitable[T]],
        *,
        retry: bool = True,
        block: bool | None = None,
        background: bool = False,
    ) -> T:
        """`retry` loops after a transient failure; `block` disables the lane on
        a permanent rejection. Adapters that fan one poll out over several
        requests take retry=False so a failed request returns to them, while
        keeping block=True so a rejected key still stops the lane."""
        if self.closed:
            raise RuntimeError("Scheduler is closed")
        bucket_name = self.bucket_name(provider)
        bucket = self.buckets[bucket_name]
        identity = (provider, key)
        if bucket.blocked:
            raise ProviderBlocked("Correct provider configuration and reload the integration")
        job = self.jobs.get(identity)
        if job is None:
            if len(self.jobs) >= self.max_pending:
                raise QueueFull("Provider work queue is full")
            job = Job(
                asyncio.create_task(
                    self._dispatch(
                        bucket, producer, retry, retry if block is None else block, background
                    )
                )
            )
            self.jobs[identity] = job
            if bucket.capacity and not background:
                # Register before the task gets its first turn, so an already
                # queued refresh cannot overtake this viewer.
                bucket.viewers += 1
                bucket.changed.set()

                def viewer_done(task: asyncio.Task[Any]) -> None:
                    bucket.viewers -= 1
                    bucket.changed.set()

                job.task.add_done_callback(viewer_done)
        job.waiters += 1
        try:
            result: T = await asyncio.shield(job.task)
            return result
        finally:
            job.waiters -= 1
            if job.waiters == 0:
                if not job.task.done():
                    job.task.cancel()
                if self.jobs.get(identity) is job:
                    del self.jobs[identity]
                await asyncio.gather(job.task, return_exceptions=True)

    def _retry_seconds(self, value: str | None) -> float:
        if value is None:
            return 0
        try:
            seconds = float(value)
            if seconds >= 0 and seconds < float("inf"):
                return seconds
        except ValueError:
            try:
                date = parsedate_to_datetime(value)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=UTC)
                return max(0, date.timestamp() - self.wall_clock())
            except (ValueError, TypeError, OverflowError):
                pass
        return 0

    async def _dispatch[T](
        self,
        bucket: Bucket,
        producer: Callable[[], Awaitable[T]],
        retry: bool,
        block: bool,
        background: bool,
    ) -> T:
        if not bucket.capacity:
            return await self._run(bucket, producer, retry, block)
        return await self._burst(bucket, producer, retry, block, background)

    async def _burst[T](
        self,
        bucket: Bucket,
        producer: Callable[[], Awaitable[T]],
        retry: bool,
        block: bool,
        background: bool,
    ) -> T:
        retry_at = 0.0
        while True:
            if bucket.blocked:
                raise ProviderBlocked("Correct provider configuration and reload the integration")
            now = self.clock()
            bucket.tokens = min(
                bucket.capacity, bucket.tokens + max(0, now - bucket.updated) / bucket.interval
            )
            bucket.updated = now
            ready = max(
                bucket.cooldown, retry_at, now + max(0, 1 - bucket.tokens) * bucket.interval
            )
            if bucket.limit:
                while bucket.starts and bucket.starts[0] <= now - 60:
                    bucket.starts.popleft()
                if len(bucket.starts) >= bucket.limit:
                    # A reduced limit on reload may leave more than limit starts.
                    ready = max(ready, bucket.starts[-bucket.limit] + 60)
            if background:
                ready = max(ready, bucket.refresh_after)
            bucket.changed.clear()
            if bucket.in_flight >= bucket.concurrency or (
                background and (bucket.viewers or bucket.refreshing)
            ):
                await bucket.changed.wait()
                continue
            if ready > now:
                # Wake promptly when foreground demand changes while a refresh waits.
                sleeper = asyncio.ensure_future(self.sleep(ready - now))
                changed = asyncio.create_task(bucket.changed.wait())
                try:
                    await asyncio.wait((sleeper, changed), return_when=asyncio.FIRST_COMPLETED)
                finally:
                    sleeper.cancel()
                    changed.cancel()
                    await asyncio.gather(sleeper, changed, return_exceptions=True)
                continue
            if bucket.limit:
                bucket.starts.append(now)
            bucket.tokens -= 1
            bucket.in_flight += 1
            if background:
                bucket.refreshing = True
                bucket.refresh_after = now + bucket.interval
            bucket.state = "requesting"
            try:
                async with asyncio.timeout(self.request_timeout):
                    result = await producer()
            except (ProviderError, TimeoutError, OSError) as error:
                if isinstance(error, ProviderError) and error.status != 429 and error.status < 500:
                    bucket.state = "unavailable"
                    if block:
                        bucket.blocked = True
                        bucket.state = "configuration_required"
                        raise ProviderBlocked("Provider rejected the request") from error
                    raise
                # Failures completing during an existing pause belong to the same
                # outage: honour longer Retry-After without stepping backoff again.
                retry_after = (
                    self._retry_seconds(error.retry_after)
                    if isinstance(error, ProviderError)
                    else 0
                )
                if bucket.cooldown <= self.clock():
                    bucket.failures += 1
                    if bucket.failures >= bucket.failure_tolerance or (
                        isinstance(error, ProviderError) and error.status == 429
                    ):
                        exponent = max(0, bucket.failures - bucket.failure_tolerance)
                        delay = min(900, 30 * 2 ** min(exponent, 5))
                        bucket.cooldown = self.clock() + min(900, delay * (1 + 0.2 * self.jitter()))
                bucket.cooldown = max(bucket.cooldown, self.clock() + retry_after)
                bucket.state = "cooldown" if bucket.cooldown > self.clock() else "unavailable"
                if not retry:
                    raise
                if bucket.limit:
                    # Delay this retry without holding a concurrency slot or
                    # pausing unrelated tiles after an isolated failure.
                    retry_at = self.clock() + bucket.interval
            else:
                bucket.failures = 0
                bucket.state = "cooldown" if bucket.cooldown > self.clock() else "current"
                return result
            finally:
                bucket.in_flight -= 1
                if background:
                    bucket.refreshing = False
                if bucket.state == "requesting":
                    bucket.state = "cooldown" if bucket.cooldown > self.clock() else "idle"
                bucket.changed.set()

    async def _run[T](
        self, bucket: Bucket, producer: Callable[[], Awaitable[T]], retry: bool, block: bool
    ) -> T:
        async with bucket.lock:
            while True:
                if bucket.blocked:
                    raise ProviderBlocked(
                        "Correct provider configuration and reload the integration"
                    )
                now = self.clock()
                while bucket.starts and bucket.starts[0] <= now - 60:
                    bucket.starts.popleft()
                ready = max(bucket.next_start, bucket.cooldown)
                if bucket.limit and len(bucket.starts) >= bucket.limit:
                    ready = max(ready, bucket.starts[0] + 60)
                if ready > now:
                    await self.sleep(ready - now)
                    continue
                bucket.next_start = now + bucket.interval
                if bucket.limit:
                    bucket.starts.append(now)
                bucket.state = "requesting"
                try:
                    async with asyncio.timeout(self.request_timeout):
                        result = await producer()
                except ProviderError as error:
                    if error.status != 429 and error.status < 500:
                        if not block:
                            # Assets fail per resource. One missing/denied tile or
                            # avatar must not disable unrelated URLs in this lane.
                            bucket.state = "unavailable"
                            raise
                        bucket.blocked = True
                        bucket.state = "configuration_required"
                        raise ProviderBlocked(
                            "Provider rejected the request; correct configuration and reload"
                        ) from error
                    bucket.failures += 1
                    delay = min(900, 30 * 2 ** min(bucket.failures - 1, 5))
                    delay = min(900, delay * (1 + 0.2 * self.jitter()))
                    bucket.cooldown = self.clock() + max(
                        delay, self._retry_seconds(error.retry_after)
                    )
                    bucket.state = "cooldown"
                    if not retry:
                        raise
                except (TimeoutError, OSError):
                    bucket.failures += 1
                    delay = min(900, 30 * 2 ** min(bucket.failures - 1, 5))
                    bucket.cooldown = self.clock() + min(900, delay * (1 + 0.2 * self.jitter()))
                    bucket.state = "cooldown"
                    if not retry:
                        raise
                except asyncio.CancelledError:
                    if bucket.state == "requesting":
                        bucket.state = "cooldown" if bucket.cooldown > self.clock() else "idle"
                    raise
                except Exception:
                    if bucket.state == "requesting":
                        bucket.state = (
                            "cooldown" if bucket.cooldown > self.clock() else "unavailable"
                        )
                    raise
                else:
                    bucket.failures = 0
                    bucket.state = "current"
                    return result

    async def close(self) -> None:
        self.closed = True
        tasks = [job.task for job in self.jobs.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.jobs.clear()

    def diagnostics(self) -> dict[str, Any]:
        return {
            "pending": len(self.jobs),
            "providers": {
                name: {
                    "interval_s": bucket.interval,
                    "state": bucket.state,
                    "backoff_s": max(0, bucket.cooldown - self.clock()),
                    "failures": bucket.failures,
                }
                for name, bucket in self.buckets.items()
            },
        }
