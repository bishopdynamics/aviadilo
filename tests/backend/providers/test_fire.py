"""Synthetic FIRMS CSV, key confinement and real shared-service fire collection.

No test in this module ever contacts NASA FIRMS: every response is constructed
here and handed to the adapter through a fake session.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from aiohttp import ClientConnectionError, ClientSession
from homeassistant.core import HomeAssistant

from custom_components.aviadilo.cache import Cache
from custom_components.aviadilo.const import DEFAULTS, FIRE_KEY_MESSAGE, FIRE_SOURCES
from custom_components.aviadilo.models import CollectionArea
from custom_components.aviadilo.providers.base import MAX_BODY_BYTES, MAX_RECORDS
from custom_components.aviadilo.providers.nasa_firms import (
    DAY_RANGE,
    NasaFirmsProvider,
    bearing_deg,
    bounds,
    distance_m,
    parse,
    verify_map_key,
)
from custom_components.aviadilo.scheduler import ProviderBlocked, ProviderError, Scheduler
from custom_components.aviadilo.service import AviadiloService, Demand, Viewer
from custom_components.aviadilo.websocket import validate_event

KEY = "SECRETKEY123"
NOW = 1789495200.0  # 2026-09-15T18:00:00Z
AREA: CollectionArea = {"latitude": 34.1, "longitude": -117.72, "radius_m": 250000}
COLUMNS = [
    "latitude",
    "longitude",
    "bright_ti4",
    "scan",
    "track",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "version",
    "bright_ti5",
    "frp",
    "daynight",
]
ROW = {
    "latitude": "34.10000",
    "longitude": "-117.72000",
    "bright_ti4": "331.2",
    "scan": "0.39",
    "track": "0.36",
    "acq_date": "2026-09-15",
    "acq_time": "1742",
    "satellite": "N20",
    "instrument": "VIIRS",
    "confidence": "h",
    "version": "2.0NRT",
    "bright_ti5": "295.4",
    "frp": "12.5",
    "daynight": "D",
}


def csv(rows: list[dict[str, str]], columns: list[str] | None = None) -> bytes:
    names = columns if columns is not None else COLUMNS
    lines = [",".join(names)]
    lines.extend(",".join(row.get(name, "") for name in names) for row in rows)
    return ("\n".join(lines) + "\n").encode()


class Response:
    def __init__(
        self,
        body: bytes = b"",
        status: int = 200,
        headers: dict[str, str] | None = None,
        content_type: str = "text/plain",
    ) -> None:
        self.status = status
        self.headers = headers or {}
        self.content_type = content_type
        self.raw = body
        self.content = self
        self.started = asyncio.Event()
        self.gate: asyncio.Event | None = None
        self.closed = False

    async def __aenter__(self) -> Response:
        self.started.set()
        return self

    async def __aexit__(self, *args: Any) -> None:
        self.closed = True

    async def iter_chunked(self, size: int) -> AsyncIterator[bytes]:
        if self.gate:
            await self.gate.wait()
        for offset in range(0, len(self.raw), size):
            yield self.raw[offset : offset + size]


class Session:
    """Answers by URL shape so source order and the status call stay explicit."""

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, **kwargs: Any) -> Any:
        self.calls.append((url, kwargs))
        assert self.responses, f"Unexpected provider fetch: {url}"
        answer = self.responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Clock:
    def __init__(self, value: float = 0.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value

    async def sleep(self, delay: float) -> None:
        self.value += delay
        await asyncio.sleep(0)


def scheduler(clock: Clock | None = None) -> Scheduler:
    ticker = clock or Clock()
    return Scheduler(
        deepcopy(DEFAULTS["provider_pacing"]),
        clock=ticker,
        sleep=ticker.sleep,
        jitter=lambda: 0,
    )


def adapter(
    session: Any,
    cache: Cache,
    *,
    sources: tuple[str, ...] = FIRE_SOURCES,
    queue: Scheduler | None = None,
    now: float = NOW,
) -> NasaFirmsProvider:
    return NasaFirmsProvider(
        cast(ClientSession, session),
        cache,
        queue or scheduler(),
        KEY,
        sources=sources,
        clock=lambda: now,
    )


async def cache_at(path: Path) -> Cache:
    # Fixture rows are dated around NOW; a real clock would expire them.
    cache = Cache(path, clock=lambda: NOW)
    await cache.start()
    return cache


def validated(result: dict[str, Any]) -> dict[str, Any]:
    return validate_event(
        {
            "kind": "fire-hotspots",
            "schema_version": 1,
            "subscription_id": 1,
            "revision": 0,
            **result,
        }
    )


def test_parses_both_header_shapes_confidence_spellings_and_tiers() -> None:
    without_instrument = [name for name in COLUMNS if name != "instrument"]
    rows = [
        {**ROW, "confidence": "low", "version": "2.0URT", "acq_time": "0005"},
        {**ROW, "confidence": "N", "version": "2.0RT", "latitude": "34.2"},
        {**ROW, "confidence": "high", "version": "", "latitude": "34.3", "satellite": "N21"},
        {**ROW, "confidence": "n", "version": "1.0", "latitude": "34.4", "satellite": "N"},
    ]
    full, dropped, capped = parse(csv(rows), NOW)
    lean, lean_dropped, _ = parse(csv(rows, without_instrument), NOW)
    assert not dropped and not lean_dropped and not capped
    assert [record["confidence"] for record in full] == ["low", "nominal", "high", "nominal"]
    assert [record["tier"] for record in full] == ["urt", "rt", "nrt", "nrt"]
    assert parse(csv([ROW]), NOW)[0][0]["tier"] == "nrt"  # 2.0NRT is not 2.0RT
    assert [record["satellite"] for record in full] == ["N20", "N20", "N21", "N"]
    assert [record["id"] for record in lean] == [record["id"] for record in full]
    assert full[0]["acquired"] == "2026-09-15T00:05:00Z"
    assert full[0]["age_s"] == NOW - 1789430700.0
    assert full[1]["acquired"] == "2026-09-15T17:42:00Z"
    assert full[1]["age_s"] == 1080
    assert full[0]["frp_mw"] == 12.5
    assert full[0]["bright_ti4_k"] == 331.2 and full[0]["bright_ti5_k"] == 295.4
    assert full[0]["scan_km"] == 0.39 and full[0]["track_km"] == 0.36
    assert len({record["id"] for record in full}) == 4
    validated(
        {
            "provider": "nasa_firms",
            "fetched_at": "2026-09-15T18:00:00Z",
            "window_start": "2026-09-13T18:00:00Z",
            "sources": list(FIRE_SOURCES),
            "records": full,
            "truncated": False,
        }
    )


@pytest.mark.parametrize(
    "change",
    [
        {"latitude": ""},
        {"latitude": "not-a-number"},
        {"latitude": "91"},
        {"longitude": "181"},
        {"acq_date": ""},
        {"acq_date": "2026-13-01"},
        {"acq_time": ""},
        {"acq_time": "99999"},
        {"satellite": "NPP"},
        {"satellite": ""},
        {"confidence": "medium"},
        {"daynight": "X"},
    ],
)
def test_malformed_rows_are_dropped_and_counted(change: dict[str, str]) -> None:
    records, dropped, _ = parse(csv([{**ROW, **change}, ROW]), NOW)
    assert dropped == 1
    assert [record["id"] for record in records] == [parse(csv([ROW]), NOW)[0][0]["id"]]


@pytest.mark.parametrize(
    "clock,expected",
    [
        ("943", "2026-09-15T09:43:00Z"),
        ("5", "2026-09-15T00:05:00Z"),
        ("0", "2026-09-15T00:00:00Z"),
        ("2359", "2026-09-15T23:59:00Z"),
        ("09:43", "2026-09-15T09:43:00Z"),
    ],
)
def test_unpadded_field_of_day_is_read_as_a_number(clock: str, expected: str) -> None:
    records, dropped, _ = parse(csv([{**ROW, "acq_time": clock}]), NOW + 86400)
    assert dropped == 0 and records[0]["acquired"] == expected


@pytest.mark.parametrize("clock", ["2460", "1275", "99999", "", "abc"])
def test_an_impossible_field_of_day_drops_the_row(clock: str) -> None:
    assert parse(csv([{**ROW, "acq_time": clock}]), NOW) == ([], 1, False)


def test_rows_older_than_the_window_are_excluded_without_counting_as_dropped() -> None:
    old = {**ROW, "acq_date": "2026-09-10"}
    records, dropped, _ = parse(csv([old, ROW]), NOW)
    assert len(records) == 1 and dropped == 0
    assert records[0]["age_s"] <= 172800


def test_header_only_and_empty_bodies_are_successful_and_empty() -> None:
    assert parse(csv([]), NOW) == ([], 0, False)
    assert parse(b"", NOW) == ([], 0, False)


def test_a_body_without_the_expected_columns_is_an_upstream_failure() -> None:
    with pytest.raises(ProviderError):
        parse(b"Invalid MAP_KEY.\n", NOW)


def test_duplicate_rows_collapse_to_one_identity() -> None:
    records, _, _ = parse(csv([ROW, dict(ROW)]), NOW)
    assert len({record["id"] for record in records}) == 1


def test_bounds_are_clamped_never_wrapped() -> None:
    west, south, east, north = bounds(AREA)
    assert south < AREA["latitude"] < north and west < AREA["longitude"] < east
    polar = bounds({"latitude": 89.9, "longitude": 179.9, "radius_m": 500000})
    assert (polar[0], polar[2], polar[3]) == (-180.0, 180.0, 90.0)
    assert polar[1] == pytest.approx(85.403, abs=0.01)
    with pytest.raises(ValueError):
        bounds({"latitude": float("nan"), "longitude": 0, "radius_m": 1000})


async def test_request_shape_never_carries_the_key_into_cache_identity(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    session = Session(Response(csv([ROW])), Response(csv([])))
    provider = adapter(session, cache)
    try:
        result = await provider.fetch(AREA)
        assert len(session.calls) == 2
        for (url, kwargs), source in zip(session.calls, FIRE_SOURCES, strict=True):
            assert url.startswith("https://firms.modaps.eosdis.nasa.gov/api/area/csv/")
            assert url.endswith(f"/{source}/-120.4351,31.8517,-115.0049,36.3483/2")
            assert KEY in url and kwargs == {"allow_redirects": False}
        assert DAY_RANGE == 2
        keys = [provider.address(source, AREA)[0] for source in FIRE_SOURCES]
        assert keys == [
            f"nasa_firms:{source}:-120.4351,31.8517,-115.0049,36.3483:2" for source in FIRE_SOURCES
        ]
        assert all(KEY not in key for key in keys)
        names = [name for name in (tmp_path / "cache").iterdir()]
        assert names and all(KEY not in name.name for name in names)
        assert result["sources"] == list(FIRE_SOURCES) and len(result["records"]) == 1
        assert result["window_start"] == "2026-09-13T18:00:00Z"
        assert result["fetched_at"] == "2026-09-15T18:00:00Z"
        validated(cast(dict[str, Any], result))
    finally:
        await cache.close()


async def test_records_outside_the_radius_are_clipped(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    far = {**ROW, "latitude": "36.45000", "longitude": "-117.72000"}
    session = Session(Response(csv([ROW, far])), Response(csv([])))
    try:
        result = await adapter(session, cache).fetch(AREA)
        assert len(result["records"]) == 1
        assert result["records"][0]["latitude"] == 34.1
    finally:
        await cache.close()


async def test_record_and_body_caps_mark_the_snapshot_truncated(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    rows = [{**ROW, "latitude": f"{34.0 + index * 1e-5:.5f}"} for index in range(MAX_RECORDS + 5)]
    session = Session(Response(csv(rows)), Response(csv([])))
    try:
        result = await adapter(session, cache).fetch(AREA)
        assert result["truncated"] and len(result["records"]) == MAX_RECORDS
    finally:
        await cache.close()
    cache = await cache_at(tmp_path / "second")
    filler = {**ROW, "version": "2.0NRT" + "A" * 400}
    oversize = csv([filler] * (MAX_BODY_BYTES // 450 + 40))
    assert len(oversize) > MAX_BODY_BYTES
    session = Session(Response(oversize), Response(csv([])))
    try:
        result = await adapter(session, cache).fetch(AREA)
        assert result["truncated"] and result["records"]
        # A capped body is an incomplete representation and is never cached.
        assert cache.diagnostics()["entries"] == 1
    finally:
        await cache.close()


async def test_one_failing_source_still_publishes_the_other(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    clock = Clock()
    session = Session(Response(status=500), Response(csv([ROW])))
    try:
        result = await adapter(session, cache, queue=scheduler(clock)).fetch(AREA)
        assert result["sources"] == [FIRE_SOURCES[1]]
        assert len(result["records"]) == 1 and len(session.calls) == 2
    finally:
        await cache.close()


async def test_every_source_failing_re_raises_the_last_error(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    clock = Clock()
    session = Session(Response(status=500), Response(status=503, headers={"Retry-After": "120"}))
    try:
        with pytest.raises(ProviderError) as error:
            await adapter(session, cache, queue=scheduler(clock)).fetch(AREA)
        assert error.value.status == 503 and error.value.retry_after == "120"
    finally:
        await cache.close()


async def test_empty_csv_from_both_sources_is_a_successful_empty_poll(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    session = Session(Response(csv([])), Response(csv([])))
    try:
        result = await adapter(session, cache).fetch(AREA)
        assert result["records"] == [] and result["sources"] == list(FIRE_SOURCES)
        assert result["truncated"] is False
        validated(cast(dict[str, Any], result))
    finally:
        await cache.close()


async def test_exhausted_allowance_is_classified_as_a_rate_limit(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    report = json.dumps({"current_transactions": 5000, "transaction_limit": 5000}).encode()
    session = Session(Response(status=403), Response(report))
    try:
        with pytest.raises(ProviderError) as error:
            await adapter(session, cache, sources=(FIRE_SOURCES[0],)).fetch(AREA)
        assert error.value.status == 429 and error.value.retry_after == "600"
        assert session.calls[1][0].endswith("/mapserver/mapkey_status/")
        assert session.calls[1][1]["params"] == {"MAP_KEY": KEY}
    finally:
        await cache.close()


@pytest.mark.parametrize(
    "answer",
    [
        Response(b"Invalid MAP_KEY. Please enter a valid MAP_KEY."),
        Response(b"{}", status=500),
        Response(json.dumps({"current_transactions": 1, "transaction_limit": 5000}).encode()),
        ClientConnectionError("unreachable"),
    ],
)
async def test_other_forbidden_answers_block_the_lane(tmp_path: Path, answer: Any) -> None:
    cache = await cache_at(tmp_path / "cache")
    queue = scheduler()
    session = Session(Response(status=403), answer)
    try:
        with pytest.raises(ProviderBlocked):
            await adapter(session, cache, sources=(FIRE_SOURCES[0],), queue=queue).fetch(AREA)
        assert queue.buckets["nasa_firms"].blocked
        assert queue.buckets["nasa_firms"].state == "configuration_required"
    finally:
        await cache.close()


async def test_retry_after_is_honoured_on_an_explicit_rate_limit(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    clock = Clock()
    queue = scheduler(clock)
    session = Session(Response(status=429, headers={"Retry-After": "900"}))
    try:
        with pytest.raises(ProviderError):
            await adapter(session, cache, sources=(FIRE_SOURCES[0],), queue=queue).fetch(AREA)
        assert queue.buckets["nasa_firms"].cooldown >= 900
        assert queue.buckets["nasa_firms"].state == "cooldown"
    finally:
        await cache.close()


async def test_a_blocked_lane_reports_configuration_required(tmp_path: Path) -> None:
    cache = await cache_at(tmp_path / "cache")
    queue = scheduler()
    session = Session(Response(status=403), Response(b"Invalid MAP_KEY."))
    try:
        with pytest.raises(ProviderBlocked):
            await adapter(session, cache, queue=queue).fetch(AREA)
        assert queue.buckets["nasa_firms"].blocked
        assert queue.buckets["nasa_firms"].state == "configuration_required"
    finally:
        await cache.close()


async def test_no_conditional_request_is_made_and_no_cache_is_still_stored(
    tmp_path: Path,
) -> None:
    clock = [NOW]
    cache = Cache(tmp_path / "cache", clock=lambda: clock[0])
    await cache.start()
    headers = {"Cache-Control": "no-cache"}
    session = Session(
        Response(csv([ROW]), headers=headers, content_type="text/plain"),
        Response(csv([]), headers=headers),
        Response(csv([ROW]), headers=headers),
        Response(csv([]), headers=headers),
    )
    provider = NasaFirmsProvider(
        cast(ClientSession, session), cache, scheduler(), KEY, clock=lambda: clock[0]
    )
    try:
        first = await provider.fetch(AREA)
        assert cache.diagnostics()["entries"] == 2
        clock[0] += 60
        again = await provider.fetch(AREA)
        assert all("headers" not in kwargs for _, kwargs in session.calls)
        assert len(session.calls) == 4
        assert [record["id"] for record in again["records"]] == [
            record["id"] for record in first["records"]
        ]
        assert again["records"][0]["age_s"] == first["records"][0]["age_s"] + 60
    finally:
        await cache.close()


@pytest.mark.parametrize(
    "content_type,accepted",
    [("text/plain", True), ("text/csv", True), ("", True), ("application/json", False)],
)
async def test_only_textual_bodies_are_parsed(
    tmp_path: Path, content_type: str, accepted: bool
) -> None:
    cache = await cache_at(tmp_path / "cache")
    session = Session(
        Response(csv([ROW]), content_type=content_type),
        Response(csv([]), content_type="text/plain"),
    )
    try:
        if accepted:
            assert len((await adapter(session, cache).fetch(AREA))["records"]) == 1
        else:
            with pytest.raises(ProviderError) as error:
                await adapter(session, cache, sources=(FIRE_SOURCES[0],)).fetch(AREA)
            assert error.value.status == 502
    finally:
        await cache.close()


@pytest.mark.parametrize(
    "answer,accepted",
    [
        (Response(json.dumps({"transaction_limit": 5000}).encode()), True),
        (Response(b"Invalid MAP_KEY."), False),
        (Response(b"{}", status=404), False),
        (ClientConnectionError("offline"), True),
        (TimeoutError(), True),
    ],
)
async def test_key_verification_accepts_an_unreachable_endpoint(
    caplog: pytest.LogCaptureFixture, answer: Any, accepted: bool
) -> None:
    session = Session(answer)
    assert await verify_map_key(cast(ClientSession, session), KEY) is accepted
    assert KEY not in caplog.text


def test_distance_and_bearing_from_the_anchor() -> None:
    assert distance_m(0, 0, 0, 0) == 0
    assert distance_m(34.1, -117.72, 34.1, -117.72) == 0
    north = distance_m(34.0, -117.0, 35.0, -117.0)
    assert north == pytest.approx(111195, rel=0.001)
    assert bearing_deg(34.0, -117.0, 35.0, -117.0) == pytest.approx(0, abs=0.001)
    assert bearing_deg(34.0, -117.0, 34.0, -116.0) == pytest.approx(90, abs=0.5)


def viewer(identifier: int, events: list[dict[str, Any]], demand: Demand) -> Viewer:
    return Viewer(
        identifier,
        0,
        "test",
        demand,
        {"south": 33, "north": 35, "west": -119, "east": -117, "zoom": 8},
        events.append,
        lambda reason: None,
    )


async def until(predicate: Any) -> None:
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.005)


def configured(hass: HomeAssistant, **changes: Any) -> AviadiloService:
    """Real service on a synthetic monotonic clock, so lane spacing is instant."""
    hass.config.latitude, hass.config.longitude = 34.1, -117.72
    config = deepcopy(DEFAULTS)
    config.update({"firms_map_key": KEY, **changes})
    ticker = [0.0]
    service = AviadiloService(hass, config, clock=lambda: ticker[0])

    async def advance(delay: float) -> None:
        ticker[0] += delay
        # Keep test viewers' leases alive across synthetic pacing waits.
        for lease in service.leases.values():
            lease.expires = ticker[0] + 60
        await asyncio.sleep(0)

    service.scheduler.sleep = advance
    return service


async def test_background_collection_runs_without_viewers(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The service uses the real wall clock here, so the detection must be recent.
    recent = datetime.now(UTC) - timedelta(hours=1)
    row = {**ROW, "acq_date": recent.strftime("%Y-%m-%d"), "acq_time": recent.strftime("%H%M")}
    session = Session(Response(csv([row])), Response(csv([])))
    service = configured(hass)
    monkeypatch.setattr(service.session, "get", session.get)
    monkeypatch.setattr(service, "_register_wind", lambda: None)
    await service.start()
    try:
        assert "fire" in service.producers
        await until(lambda: service.fire_snapshot is not None)
        snapshot = service.fire_snapshot
        assert snapshot is not None and len(snapshot["records"]) == 1
        assert not service.viewers
        assert service.info()["capabilities"]["fire"] == ["nasa_firms"]
        assert service.diagnostics()["fire"]["records"] == 1
        assert service.diagnostics()["fire"]["sources_ok"] == 2
    finally:
        await service.close()


async def test_no_key_means_no_producer_and_an_explanatory_status(hass: HomeAssistant) -> None:
    service = AviadiloService(hass, deepcopy(DEFAULTS))
    await service.start()
    try:
        assert "fire" not in service.producers and service.fire_adapter is None
        events: list[dict[str, Any]] = []
        current = viewer(1, events, Demand(fire=True))
        service.watch("one", current)
        service.initial("one")
        status = service.status_event(current)
        validate_event(status)
        entry = next(item for item in status["statuses"] if item["layer"] == "fire")
        assert entry["state"] == "unavailable" and entry["message"] == FIRE_KEY_MESSAGE
        assert "fire" not in service.tasks
        assert service.info()["capabilities"]["fire"] == []
    finally:
        await service.close()


async def test_two_viewers_share_one_poll_and_a_late_joiner_is_replayed(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_source = Response(csv([ROW]))
    first_source.gate = asyncio.Event()
    session = Session(first_source, Response(csv([])))
    service = configured(hass)
    monkeypatch.setattr(service.session, "get", session.get)
    monkeypatch.setattr(service, "_register_wind", lambda: None)
    await service.start()
    first: list[dict[str, Any]] = []
    second: list[dict[str, Any]] = []
    try:
        service.watch("one", viewer(1, first, Demand(fire=True)))
        service.initial("one")
        await first_source.started.wait()
        service.watch("two", viewer(2, second, Demand(fire=True)))
        service.initial("two")
        first_source.gate.set()
        await until(lambda: any(event["kind"] == "fire-hotspots" for event in second))
        assert len(session.calls) == 2
        assert any(event["kind"] == "fire-hotspots" for event in first)
        # Dropping the layer never stops collection while a key is configured.
        service.watch("one", viewer(1, first, Demand(aircraft=True)))
        service.reconcile()
        assert "fire" in service.tasks and service.fire_snapshot is not None
    finally:
        await service.close()


async def test_the_key_never_reaches_diagnostics_events_or_logs(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    session = Session(
        Response(csv([ROW])),
        Response(csv([])),
        Response(status=403),
        Response(b"Invalid MAP_KEY."),
    )
    service = configured(hass, fire_interval_s=300)
    monkeypatch.setattr(service.session, "get", session.get)
    monkeypatch.setattr(service, "_register_wind", lambda: None)
    events: list[dict[str, Any]] = []
    await service.start()
    try:
        service.watch("one", viewer(1, events, Demand(fire=True)))
        service.initial("one")
        await until(lambda: any(event["kind"] == "fire-hotspots" for event in events))
        service.scheduler.buckets["nasa_firms"].next_start = 0
        service.tasks["fire"].cancel()
        await until(lambda: "fire" not in service.tasks)
        service.reconcile()
        await until(lambda: service.product_states.get("fire") == "configuration_required")
        exposed = [
            json.dumps(service.diagnostics()),
            json.dumps(await entry_diagnostics(hass, service)),
            json.dumps(service.info()),
            json.dumps(events),
            json.dumps(service.status_event(next(iter(service.viewers.values())))),
            caplog.text,
            "".join(path.name for path in service.cache.directory.iterdir()),
            "".join(service.snapshots),
        ]
        for payload in exposed:
            assert KEY not in payload
        status = service.status_event(next(iter(service.viewers.values())))
        entry = next(item for item in status["statuses"] if item["layer"] == "fire")
        assert entry["message"] == FIRE_KEY_MESSAGE
    finally:
        await service.close()


async def entry_diagnostics(hass: HomeAssistant, service: AviadiloService) -> dict[str, Any]:
    from custom_components.aviadilo.const import DOMAIN
    from custom_components.aviadilo.diagnostics import async_get_config_entry_diagnostics

    hass.data[DOMAIN] = service
    try:
        return await async_get_config_entry_diagnostics(hass, cast(Any, None))
    finally:
        hass.data.pop(DOMAIN, None)


async def test_a_partly_answered_poll_reports_stale(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = Session(Response(csv([ROW])), Response(status=500))
    service = configured(hass)
    monkeypatch.setattr(service.session, "get", session.get)
    monkeypatch.setattr(service, "_register_wind", lambda: None)
    await service.start()
    events: list[dict[str, Any]] = []
    try:
        current = viewer(1, events, Demand(fire=True))
        service.watch("one", current)
        await until(lambda: service.fire_snapshot is not None)
        snapshot = service.fire_snapshot
        assert snapshot is not None and snapshot["sources"] == [FIRE_SOURCES[0]]
        status = service.status_event(current)
        validate_event(status)
        entry = next(item for item in status["statuses"] if item["layer"] == "fire")
        assert entry["state"] == "stale" and entry["provider"] == "nasa_firms"
    finally:
        await service.close()
