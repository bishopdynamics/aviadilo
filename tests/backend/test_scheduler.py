"""Deterministic provider aggregate rate, retry and cancellation regressions."""

import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from email.utils import format_datetime

import pytest

from custom_components.aviadilo.const import DEFAULTS
from custom_components.aviadilo.scheduler import (
    ProviderBlocked,
    ProviderError,
    QueueFull,
    Scheduler,
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.delays: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.delays.append(delay)
        self.now += delay
        await asyncio.sleep(0)


@pytest.mark.parametrize(
    "provider,interval,count",
    [
        ("adsb_fi", 2, 4),
        ("adsb_lol", 10, 4),
        ("rainviewer", 1.2, 101),
        ("noaa_mrms", 2, 61),
        ("dwd_icon_global", 6, 21),
        ("nasa_firms", 10, 4),
    ],
)
async def test_pacing(provider: str, interval: float, count: int) -> None:
    clock = Clock()
    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)
    starts = []

    async def fetch() -> float:
        starts.append(clock())
        return clock()

    for i in range(count):
        await queue.request(provider, str(i), fetch)
    assert all(b - a >= interval - 1e-9 for a, b in zip(starts, starts[1:], strict=False))
    if provider == "rainviewer":
        assert all(starts[i + 50] - starts[i] >= 60 - 1e-9 for i in range(51))
    await queue.close()


async def test_noaa_bucket_and_conservative_options() -> None:
    clock = Clock()
    pacing = deepcopy(DEFAULTS["provider_pacing"])
    pacing["noaa_requests_per_minute"] = 15
    queue = Scheduler(pacing, clock=clock, sleep=clock.sleep)

    async def fetch() -> float:
        return clock()

    assert await queue.request("noaa_mrms", "metadata", fetch) == 0
    assert await queue.request("noaa_ksox", "tile", fetch) == 4
    await queue.close()


async def test_coalescing_one_waiter_cancel_bound_and_unload() -> None:
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0
    queue = Scheduler(DEFAULTS["provider_pacing"], max_pending=1)

    async def fetch() -> int:
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        return 7

    first = asyncio.create_task(queue.request("adsb_fi", "same", fetch))
    await started.wait()
    second = asyncio.create_task(queue.request("adsb_fi", "same", fetch))
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    with pytest.raises(QueueFull):
        await queue.request("adsb_fi", "other", fetch)
    release.set()
    assert await second == 7
    assert calls == 1
    release.clear()
    pending = asyncio.create_task(queue.request("adsb_fi", "next", fetch))
    await asyncio.sleep(0)
    await queue.close()
    with pytest.raises(asyncio.CancelledError):
        await pending
    assert not queue.jobs


@pytest.mark.parametrize("header", ["120", format_datetime(datetime.fromtimestamp(1120, UTC))])
async def test_retry_after_seconds_and_date(header: str) -> None:
    clock = Clock()
    queue = Scheduler(
        DEFAULTS["provider_pacing"],
        clock=clock,
        wall_clock=lambda: 1000 + clock(),
        sleep=clock.sleep,
        jitter=lambda: 0,
    )
    calls = 0

    async def fetch() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderError(429, header)
        return "ok"

    assert await queue.request("rainviewer", "retry", fetch) == "ok"
    assert clock() == 120
    await queue.close()


async def test_backoff_permanent_error_and_no_repetition() -> None:
    clock = Clock()
    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0)
    calls = 0

    async def fetch() -> None:
        nonlocal calls
        calls += 1
        raise ProviderError(503 if calls < 8 else 401)

    with pytest.raises(ProviderBlocked):
        await queue.request("adsb_fi", "retry", fetch)
    assert clock.delays == [30, 60, 120, 240, 480, 900, 900]
    with pytest.raises(ProviderBlocked):
        await queue.request("adsb_fi", "different", fetch)
    assert calls == 8
    await queue.close()


async def test_cancelled_cooldown_survives_reload() -> None:
    clock = Clock()
    sleeping = asyncio.Event()

    async def sleep(delay: float) -> None:
        sleeping.set()
        await asyncio.Future[None]()

    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=sleep, jitter=lambda: 0)

    async def fail() -> None:
        raise ProviderError(429, "120")

    task = asyncio.create_task(queue.request("adsb_fi", "x", fail))
    await sleeping.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await queue.close()
    replacement = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, history=queue.buckets
    )

    async def fetch() -> float:
        return clock()

    assert await replacement.request("adsb_fi", "new", fetch) == 120
    await replacement.close()


async def test_hung_producer_is_timed_out_and_backed_off() -> None:
    clock = Clock()
    queue = Scheduler(
        DEFAULTS["provider_pacing"],
        clock=clock,
        sleep=clock.sleep,
        jitter=lambda: 0,
        request_timeout=0.001,
    )
    calls = 0

    async def fetch() -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            await asyncio.Future[None]()
        return "ok"

    assert await queue.request("adsb_fi", "x", fetch) == "ok"
    assert clock() == 30
    await queue.close()


async def test_explicit_reload_recovers_permanent_error_without_resetting_slot() -> None:
    clock = Clock()
    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)

    async def fail() -> None:
        raise ProviderError(400)

    with pytest.raises(ProviderBlocked):
        await queue.request("adsb_lol", "bad", fail)
    await queue.close()
    replacement = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, history=queue.buckets
    )

    async def corrected() -> float:
        return clock()

    assert await replacement.request("adsb_lol", "corrected", corrected) == 10
    await replacement.close()


@pytest.mark.parametrize("provider,interval", [("photos", 2)])
async def test_asset_lanes_serialize_and_backoff_survives_reload(
    provider: str, interval: int
) -> None:
    clock = Clock()
    scheduler = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0
    )

    async def fetch() -> float:
        return clock()

    assert await scheduler.request(provider, "one", fetch, retry=False) == 0
    assert await scheduler.request(provider, "two", fetch, retry=False) == interval

    async def fail() -> None:
        raise ProviderError(429, "120")

    with pytest.raises(ProviderError):
        await scheduler.request(provider, "fail", fail, retry=False)
    assert clock() == 2 * interval
    await scheduler.close()
    replacement = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, history=scheduler.buckets
    )
    assert await replacement.request(provider, "three", fetch) == 120 + 2 * interval
    await replacement.close()


@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("preserved", [None, "cooldown", "configuration_required"])
async def test_ended_asset_work_clears_only_requesting_state(
    cancelled: bool, preserved: str | None
) -> None:
    clock = Clock()
    scheduler = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)
    bucket = scheduler.buckets["photos"]

    async def interrupted() -> None:
        if preserved == "cooldown":
            bucket.cooldown = 120
            bucket.state = preserved
        elif preserved == "configuration_required":
            bucket.blocked = True
            bucket.state = preserved
        if cancelled:
            raise asyncio.CancelledError
        raise ValueError("Synthetic unclassified resource error")

    with pytest.raises(asyncio.CancelledError if cancelled else ValueError):
        await scheduler.request("photos", "resource", interrupted, retry=False)
    assert bucket.state == (preserved or ("idle" if cancelled else "unavailable"))
    assert bucket.next_start == 2
    assert bucket.cooldown == (120 if preserved == "cooldown" else 0)
    assert bucket.blocked is (preserved == "configuration_required")
    assert not scheduler.jobs
    await scheduler.close()


async def test_unretried_request_can_still_block_a_lane() -> None:
    """One poll that fans out over several requests keeps per-request failures
    local, while a permanent rejection still disables the whole lane."""
    clock = Clock()
    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0)
    attempts = []

    async def transient() -> None:
        attempts.append("transient")
        raise ProviderError(503)

    async def rejected() -> None:
        attempts.append("rejected")
        raise ProviderError(403)

    with pytest.raises(ProviderError):
        await queue.request("nasa_firms", "a", transient, retry=False, block=True)
    assert attempts == ["transient"]
    assert queue.buckets["nasa_firms"].state == "cooldown"
    assert not queue.buckets["nasa_firms"].blocked
    with pytest.raises(ProviderBlocked):
        await queue.request("nasa_firms", "b", rejected, retry=False, block=True)
    assert attempts == ["transient", "rejected"]
    assert queue.buckets["nasa_firms"].blocked
    assert queue.buckets["nasa_firms"].state == "configuration_required"
    with pytest.raises(ProviderBlocked):
        await queue.request("nasa_firms", "c", rejected, retry=False, block=True)
    assert attempts == ["transient", "rejected"]
    await queue.close()


async def test_unblocked_requests_still_fail_per_resource() -> None:
    clock = Clock()
    queue = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)

    async def rejected() -> None:
        raise ProviderError(404)

    with pytest.raises(ProviderError):
        await queue.request("osm_standard", "tile", rejected, retry=False)
    assert not queue.buckets["osm_standard"].blocked
    assert queue.buckets["osm_standard"].state == "unavailable"
    await queue.close()


@pytest.mark.parametrize("interval,capacity", [(1, 200), (3, 66), (3600, 1)])
async def test_osm_allowance_refills_and_reload_preserves_consumption(
    interval: int, capacity: int
) -> None:
    clock = Clock()
    pacing = {**DEFAULTS["provider_pacing"], "osm_min_interval_s": interval}
    scheduler = Scheduler(pacing, clock=clock, sleep=clock.sleep)

    async def fetch() -> float:
        return clock()

    for i in range(capacity):
        assert await scheduler.request("osm_standard", str(i), fetch) == 0
    assert await scheduler.request("osm_standard", "refill", fetch) == interval
    await scheduler.close()
    # A changed configuration preserves spent tokens, even as debt when shrinking.
    replacement = Scheduler(
        {**pacing, "osm_min_interval_s": interval * 2},
        clock=clock,
        sleep=clock.sleep,
        history=scheduler.buckets,
    )
    bucket = replacement.buckets["osm_standard"]
    assert bucket.capacity == max(1, 200 // (interval * 2))
    assert bucket.capacity - bucket.tokens == capacity
    expected = clock() + (1 - bucket.tokens) * bucket.interval
    assert await replacement.request("osm_standard", "new", fetch) == expected
    await replacement.close()


async def test_osm_six_in_flight_and_closing_history_is_detached() -> None:
    clock = Clock()
    scheduler = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)
    gate = asyncio.Event()
    started = 0

    async def fetch() -> None:
        nonlocal started
        started += 1
        await gate.wait()

    tasks = [
        asyncio.create_task(scheduler.request("osm_standard", str(i), fetch)) for i in range(10)
    ]
    while started < 6:
        await asyncio.sleep(0)
    for _ in range(10):
        await asyncio.sleep(0)
    assert started == 6
    replacement = Scheduler(DEFAULTS["provider_pacing"], clock=clock, history=scheduler.buckets)
    assert replacement.buckets["osm_standard"].tokens == 194
    await scheduler.close()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert replacement.buckets["osm_standard"].in_flight == 0
    assert replacement.buckets["osm_standard"].tokens == 194
    await replacement.close()


@pytest.mark.parametrize("error", [ProviderError(503), TimeoutError(), OSError()])
async def test_osm_three_failures_pause_and_success_resets(error: Exception) -> None:
    clock = Clock()
    scheduler = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0
    )

    async def fail() -> None:
        raise error

    async def success() -> float:
        return clock()

    for i in range(3):
        with pytest.raises(type(error)):
            await scheduler.request("osm_standard", str(i), fail, retry=False)
        assert clock() == 0
        assert scheduler.buckets["osm_standard"].cooldown == (30 if i == 2 else 0)
    assert await scheduler.request("osm_standard", "success", success) == 30
    assert scheduler.buckets["osm_standard"].failures == 0
    await scheduler.close()


async def test_osm_in_flight_outage_counts_once_and_429_extends_pause() -> None:
    clock = Clock()
    scheduler = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0
    )
    gate = asyncio.Event()
    started = 0

    async def fail() -> None:
        nonlocal started
        started += 1
        await gate.wait()
        raise ProviderError(503)

    tasks = [
        asyncio.create_task(scheduler.request("osm_standard", str(i), fail, retry=False))
        for i in range(6)
    ]
    while started < 6:
        await asyncio.sleep(0)
    gate.set()
    await asyncio.gather(*tasks, return_exceptions=True)
    bucket = scheduler.buckets["osm_standard"]
    assert bucket.failures == 3 and bucket.cooldown == 30

    async def throttled() -> None:
        raise ProviderError(429, "120")

    with pytest.raises(ProviderError):
        await scheduler.request("osm_standard", "429", throttled, retry=False)
    assert clock() == 30 and bucket.cooldown == 150
    await scheduler.close()


@pytest.mark.parametrize("interval", [1, 3])
async def test_osm_refresh_priority_spacing_and_viewer_does_not_wait(interval: int) -> None:
    clock = Clock()
    scheduler = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)
    scheduler.buckets["osm_standard"].interval = interval
    viewer_gate, refresh_gate = asyncio.Event(), asyncio.Event()
    starts: list[tuple[str, float]] = []

    async def viewer() -> None:
        starts.append(("viewer", clock()))
        await viewer_gate.wait()

    async def refresh() -> None:
        starts.append(("refresh", clock()))
        await refresh_gate.wait()

    first = asyncio.create_task(scheduler.request("osm_standard", "v1", viewer))
    while not starts:
        await asyncio.sleep(0)
    backgrounds = [
        asyncio.create_task(scheduler.request("osm_standard", f"r{i}", refresh, background=True))
        for i in range(2)
    ]
    for _ in range(10):
        await asyncio.sleep(0)
    assert starts == [("viewer", 0)]
    viewer_gate.set()
    await first
    while len(starts) < 2:
        await asyncio.sleep(0)
    await scheduler.request("osm_standard", "v2", viewer)
    assert starts == [("viewer", 0), ("refresh", 0), ("viewer", 0)]
    refresh_gate.set()
    await asyncio.gather(*backgrounds)
    assert starts[-1] == ("refresh", interval)
    assert scheduler.buckets["osm_standard"].tokens == 197
    await scheduler.close()


async def test_osm_single_429_pauses_immediately_and_survives_reload() -> None:
    clock = Clock()
    scheduler = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, jitter=lambda: 0
    )

    async def throttled() -> None:
        raise ProviderError(429, "120")

    with pytest.raises(ProviderError):
        await scheduler.request("osm_standard", "429", throttled, retry=False)
    assert clock() == 0
    assert scheduler.buckets["osm_standard"].cooldown == 120
    await scheduler.close()
    replacement = Scheduler(
        DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep, history=scheduler.buckets
    )
    assert replacement.buckets["osm_standard"].failures == 1
    assert replacement.buckets["osm_standard"].tokens == 199

    async def success() -> float:
        return clock()

    assert await replacement.request("osm_standard", "tile", success) == 120
    await replacement.close()


async def test_waiting_viewer_overtakes_refresh_before_first_task_turn() -> None:
    clock = Clock()
    scheduler = Scheduler(DEFAULTS["provider_pacing"], clock=clock, sleep=clock.sleep)
    order = []

    async def refresh() -> None:
        order.append("refresh")

    async def viewer() -> None:
        order.append("viewer")

    background = asyncio.create_task(
        scheduler.request("osm_standard", "refresh", refresh, background=True)
    )
    foreground = asyncio.create_task(scheduler.request("osm_standard", "viewer", viewer))
    await asyncio.gather(background, foreground)
    assert order == ["viewer", "refresh"]
    assert scheduler.buckets["osm_standard"].viewers == 0
    await scheduler.close()
