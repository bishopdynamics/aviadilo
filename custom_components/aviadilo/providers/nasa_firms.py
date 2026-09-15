"""NASA FIRMS VIIRS active-fire adapter; the MAP_KEY never leaves this module.

The key appears only inside the request URL and the key-status query. It is kept
out of cache keys, cache filenames, snapshots, diagnostics and every raised
error, and upstream client exceptions are never chained or formatted, because
their messages can carry the full request URL.
"""

import asyncio
import csv
import hashlib
import io
import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from functools import partial
from typing import Any, cast

from aiohttp import ClientError, ClientSession

from ..cache import Cache, Entry
from ..const import FIRE_SOURCES
from ..models import Aircraft, CollectionArea, FireResult, Hotspot
from ..scheduler import ProviderError, Scheduler
from .base import MAX_BODY_BYTES, MAX_RECORDS, within_area

LOGGER = logging.getLogger(__name__)
BASE_URL = "https://firms.modaps.eosdis.nasa.gov"
AREA_PATH = "/api/area/csv/{key}/{source}/{bbox}/{days}"
STATUS_PATH = "/mapserver/mapkey_status/"
# Today and yesterday in UTC: DAY_RANGE 1 is nearly empty on a Pacific evening.
# One such request costs two transactions per source per day, so a two-source
# poll weighs eight against the 5,000-per-ten-minutes allowance.
DAY_RANGE = 2
WINDOW_SECONDS = 172800
STATUS_TIMEOUT_SECONDS = 15
QUOTA_COOLDOWN_SECONDS = 600
EARTH_RADIUS_M = 6371008.8
REQUIRED_COLUMNS = frozenset(
    {"latitude", "longitude", "acq_date", "acq_time", "satellite", "confidence", "daynight"}
)
CONFIDENCE = {
    "l": "low",
    "n": "nominal",
    "h": "high",
    "low": "low",
    "nominal": "nominal",
    "high": "high",
}
SATELLITES = {"N": "N", "N20": "N20", "N21": "N21"}
CONFIDENCE_RANK = {"low": 0, "nominal": 1, "high": 2}


def fixed(value: float, places: int) -> str:
    """Round-trip stable decimal text with negative zero canonicalized."""
    rounded = round(value, places)
    return format(rounded if rounded else 0.0, f".{places}f")


def decimal(value: str | None, low: float, high: float) -> float | None:
    if not value:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) and low <= parsed <= high else None


def moment(date: str | None, clock: str | None) -> float | None:
    """FIRMS splits acquisition into a UTC date and an unpadded HHMM integer.

    09:43 arrives as ``943`` and just after midnight as ``12`` or ``0``, so the
    field of day is read as a number rather than a fixed-width string.
    """
    if not date or clock is None:
        return None
    digits = re.sub(r"\D", "", clock)
    if not digits or len(digits) > 4:
        return None
    value = int(digits)
    hour, minute = divmod(value, 100)
    if hour > 23 or minute > 59:
        return None
    try:
        day = datetime.strptime(date.strip(), "%Y-%m-%d")
    except ValueError:
        return None
    return day.replace(hour=hour, minute=minute, tzinfo=UTC).timestamp()


def tier_of(release: str) -> str:
    """`2.0URT` is ultra real-time, `2.0RT` real-time, everything else NRT."""
    suffix = release.strip().upper()
    if suffix.endswith("URT"):
        return "urt"
    return "rt" if suffix.endswith("RT") and not suffix.endswith("NRT") else "nrt"


def timestamp(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat().replace("+00:00", "Z")


def bounds(area: CollectionArea) -> tuple[float, float, float, float]:
    """West/south/east/north around the anchor, clamped rather than wrapped."""
    latitude, longitude = area["latitude"], area["longitude"]
    radius = area["radius_m"]
    if not all(math.isfinite(value) for value in (latitude, longitude, radius)):
        raise ValueError("Invalid fire collection area")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180 or radius <= 0:
        raise ValueError("Invalid fire collection area")
    span_lat = math.degrees(radius / EARTH_RADIUS_M)
    cosine = math.cos(math.radians(latitude))
    span_lon = math.inf if cosine <= 1e-9 else math.degrees(radius / (EARTH_RADIUS_M * cosine))
    south, north = max(-90.0, latitude - span_lat), min(90.0, latitude + span_lat)
    if span_lon >= 180:
        return -180.0, south, 180.0, north
    return max(-180.0, longitude - span_lon), south, min(180.0, longitude + span_lon), north


def corners(box: Iterable[float]) -> str:
    return ",".join(fixed(value, 4) for value in box)


def distance_m(
    latitude: float, longitude: float, other_latitude: float, other_longitude: float
) -> float:
    delta_lat = math.radians(other_latitude - latitude)
    delta_lon = math.radians(other_longitude - longitude)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(math.radians(latitude))
        * math.cos(math.radians(other_latitude))
        * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(max(0, min(1, haversine))))


def bearing_deg(
    latitude: float, longitude: float, other_latitude: float, other_longitude: float
) -> float:
    """True course from the anchor to the detection, in degrees clockwise."""
    start, end = math.radians(latitude), math.radians(other_latitude)
    delta = math.radians(other_longitude - longitude)
    y = math.sin(delta) * math.cos(end)
    x = math.cos(start) * math.sin(end) - math.sin(start) * math.cos(end) * math.cos(delta)
    return math.degrees(math.atan2(y, x)) % 360


def identity(satellite: str, acquired: str, latitude: float, longitude: float) -> str:
    material = "|".join([satellite, acquired, fixed(latitude, 5), fixed(longitude, 5)])
    return "nasa_firms:" + hashlib.sha256(material.encode()).hexdigest()[:20]


def parse(body: bytes, fetched: float) -> tuple[list[Hotspot], int, bool]:
    """Return accepted records, the dropped-row count and a record-cap flag.

    Columns are read by header name: the Area API includes ``instrument`` for
    some sources and omits it for others.
    """
    rows = csv.reader(io.StringIO(body.decode("utf-8", "replace")))
    try:
        header = next(rows)
    except StopIteration:
        return [], 0, False
    index = {name.strip().lower(): position for position, name in enumerate(header)}
    if not REQUIRED_COLUMNS <= index.keys():
        raise ProviderError(502)
    records: list[Hotspot] = []
    dropped = 0
    capped = False
    for row in rows:
        if not any(cell.strip() for cell in row):
            continue
        if len(records) >= MAX_RECORDS:
            capped = True
            break
        cells = {
            name: row[position].strip() for name, position in index.items() if position < len(row)
        }
        latitude = decimal(cells.get("latitude"), -90, 90)
        longitude = decimal(cells.get("longitude"), -180, 180)
        acquired = moment(cells.get("acq_date"), cells.get("acq_time"))
        satellite = SATELLITES.get(cells.get("satellite", "").upper())
        confidence = CONFIDENCE.get(cells.get("confidence", "").lower())
        daynight = cells.get("daynight", "").upper()
        if (
            latitude is None
            or longitude is None
            or acquired is None
            or satellite is None
            or confidence is None
            or daynight not in ("D", "N")
        ):
            dropped += 1
            continue
        if fetched - acquired > WINDOW_SECONDS:
            continue
        scan = decimal(cells.get("scan"), 0, 10)
        track = decimal(cells.get("track"), 0, 10)
        moment_text = timestamp(acquired)
        records.append(
            {
                "id": identity(satellite, moment_text, latitude, longitude),
                "latitude": latitude,
                "longitude": longitude,
                "acquired": moment_text,
                "age_s": max(0.0, min(float(WINDOW_SECONDS), fetched - acquired)),
                "satellite": cast(Any, satellite),
                "confidence": cast(Any, confidence),
                "tier": cast(Any, tier_of(cells.get("version", ""))),
                "frp_mw": decimal(cells.get("frp"), 0, 1e9),
                "bright_ti4_k": decimal(cells.get("bright_ti4"), 0, 1000),
                "bright_ti5_k": decimal(cells.get("bright_ti5"), 0, 1000),
                "scan_km": scan if scan else None,
                "track_km": track if track else None,
                "daynight": cast(Any, daynight),
            }
        )
    return records, dropped, capped


async def read_status(session: ClientSession, map_key: str) -> dict[str, Any] | None:
    """Fetch the MAP_KEY transaction report, or None when it cannot be read."""
    body = bytearray()
    async with asyncio.timeout(STATUS_TIMEOUT_SECONDS):
        async with session.get(
            BASE_URL + STATUS_PATH, params={"MAP_KEY": map_key}, allow_redirects=False
        ) as response:
            if response.status != 200:
                return None
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > MAX_BODY_BYTES:
                    return None
    parsed = json.loads(body)
    return parsed if isinstance(parsed, dict) else None


def quantity(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


async def verify_map_key(session: ClientSession, map_key: str) -> bool:
    """Accept a key FIRMS confirms, and any key it cannot answer for offline."""
    try:
        status = await read_status(session, map_key)
    except (ClientError, TimeoutError, OSError) as error:
        # Never format the exception: its message can contain the key's URL.
        LOGGER.debug("NASA FIRMS key status unreachable (%s)", type(error).__name__)
        return True
    except (ValueError, TypeError):
        return False
    return status is not None and quantity(status.get("transaction_limit")) is not None


class NasaFirmsProvider:
    """One poll fans out to one bounded CSV request per configured source."""

    provider = "nasa_firms"

    def __init__(
        self,
        session: ClientSession,
        cache: Cache,
        scheduler: Scheduler,
        map_key: str,
        *,
        sources: Iterable[str] = FIRE_SOURCES,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.session, self.cache, self.scheduler, self.clock = session, cache, scheduler, clock
        self.sources = tuple(sources)
        self._map_key = map_key
        self.counters = {"records": 0, "dropped_rows": 0, "sources_ok": 0, "sources_failed": 0}
        self.fetched_at: float | None = None

    def address(self, source: str, area: CollectionArea) -> tuple[str, str]:
        """Cache identity carries the box and day range, never the MAP_KEY."""
        box = corners(bounds(area))
        return (
            f"{self.provider}:{source}:{box}:{DAY_RANGE}",
            BASE_URL + AREA_PATH.format(key=self._map_key, source=source, bbox=box, days=DAY_RANGE),
        )

    async def fetch(self, area: CollectionArea) -> FireResult:
        fetched = self.clock()
        records: dict[str, Hotspot] = {}
        succeeded: list[str] = []
        dropped = 0
        failures = 0
        truncated = False
        failure: Exception | None = None
        for source in self.sources:
            key, url = self.address(source, area)
            try:
                body, capped = await self.scheduler.request(
                    self.provider,
                    key,
                    partial(self._download, key, url),
                    # A transient failure returns here so the other satellite is
                    # still polled; a rejected key still stops the whole lane.
                    retry=False,
                    block=True,
                )
                parsed, skipped, limited = parse(body, fetched)
            except (ProviderError, TimeoutError, OSError) as error:
                # A retired or erroring source must not blank the whole layer.
                failures += 1
                failure = error
                continue
            dropped += skipped
            truncated = truncated or capped or limited
            for record in parsed:
                if len(records) >= MAX_RECORDS:
                    truncated = True
                    break
                if within_area(cast(Aircraft, record), area):
                    records[record["id"]] = record
            succeeded.append(source)
        if not succeeded:
            raise failure if failure is not None else ProviderError(502)
        self.counters = {
            "records": len(records),
            "dropped_rows": dropped,
            "sources_ok": len(succeeded),
            "sources_failed": failures,
        }
        self.fetched_at = fetched
        return {
            "provider": "nasa_firms",
            "fetched_at": timestamp(fetched),
            "window_start": timestamp(fetched - WINDOW_SECONDS),
            "sources": succeeded,
            "records": list(records.values()),
            "truncated": truncated,
        }

    async def _download(self, key: str, url: str) -> tuple[bytes, bool]:
        cached = await self.cache.get(key)
        if cached is not None:
            return cached.payload, False
        generation = self.cache.generation
        try:
            # The Area API answers `no-cache` and advertises no validators, so
            # there is nothing to revalidate and no conditional request to make.
            async with self.session.get(url, allow_redirects=False) as response:
                if response.status == 403:
                    raise await self._forbidden()
                if response.status != 200:
                    raise ProviderError(response.status, response.headers.get("Retry-After"))
                kind = (response.content_type or "").lower()
                # Responses arrive as text/plain; a JSON or binary document is
                # an upstream failure, never a table to parse.
                if kind and not kind.startswith("text/"):
                    raise ProviderError(502)
                now = self.clock()
                control = response.headers.get("Cache-Control", "")
                match = re.search(r'(?:^|,)\s*max-age="?(\d+)"?(?:,|$)', control, re.I)
                try:
                    age = max(0, float(response.headers.get("Age", "0")))
                    if not math.isfinite(age):
                        raise ValueError
                except ValueError:
                    age = 86400
                expiry = now + max(0, min(60, int(match[1])) - age) if match else now
                body = bytearray()
                capped = False
                async for chunk in response.content.iter_chunked(65536):
                    body.extend(chunk)
                    if len(body) > MAX_BODY_BYTES:
                        del body[MAX_BODY_BYTES:]
                        capped = True
                        break
                if capped:
                    # Discard the partial final row rather than misparsing it.
                    del body[body.rfind(b"\n") + 1 :]
                entry = Entry(
                    key,
                    self.provider,
                    "fire",
                    now,
                    expiry,
                    kind or "text/csv",
                    bytes(body),
                    None,
                    None,
                    control,
                )
                # A capped body is not a complete representation; never store it.
                if not capped:
                    await self.cache.put(entry, generation=generation)
                return entry.payload, capped
        except ClientError:
            raise ProviderError(503) from None

    async def _forbidden(self) -> ProviderError:
        """FIRMS answers 403 for both a bad key and an exhausted allowance."""
        try:
            status = await read_status(self.session, self._map_key)
        except (ClientError, TimeoutError, OSError, ValueError, TypeError):
            return ProviderError(403)
        if status is None:
            return ProviderError(403)
        current = quantity(status.get("current_transactions"))
        limit = quantity(status.get("transaction_limit"))
        if current is not None and limit is not None and current >= limit:
            return ProviderError(429, str(QUOTA_COOLDOWN_SECONDS))
        return ProviderError(403)
