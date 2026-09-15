"""Real HA flow-manager branches, round trips and graphical maintenance."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from jsonschema import validate

from custom_components.aviadilo.config_flow import AviadiloConfigFlow, resolve_anchor
from custom_components.aviadilo.const import DEFAULTS, DOMAIN
from custom_components.aviadilo.service import AviadiloService


def basic(**changes: Any) -> dict[str, Any]:
    return {
        "anchor_kind": "home",
        "aircraft_provider": "adsb_fi",
        "aircraft_radius": 50,
        "aircraft_radius_unit": "km",
        "aircraft_interval_s": 10,
        "disk_cache_mib": 512,
        "background_collection": False,
        **changes,
    }


def fire(**changes: Any) -> dict[str, Any]:
    return {
        "firms_map_key": "",
        "fire_radius": 250,
        "fire_radius_unit": "km",
        "fire_interval_s": 900,
        "fire_sensor_window_h": 24,
        "fire_sensor_min_confidence": "nominal",
        **changes,
    }


class StatusResponse:
    """Minimal aiohttp-shaped MAP_KEY status reply for the options flow."""

    def __init__(self, body: bytes = b"{}", status: int = 200) -> None:
        self.status = status
        self.body = body
        self.content = self

    async def iter_chunked(self, size: int) -> Any:
        for offset in range(0, len(self.body), size):
            yield self.body[offset : offset + size]

    async def __aenter__(self) -> StatusResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


def status_session(response: Any) -> Any:
    calls: list[tuple[str, dict[str, Any]]] = []

    class Session:
        def get(self, url: str, **kwargs: Any) -> Any:
            calls.append((url, kwargs))
            if isinstance(response, Exception):
                raise response
            return response

    session = Session()
    return session, calls


@pytest.mark.parametrize("anchor", ["home", "zone", "custom"])
async def test_real_config_manager_all_anchor_branches(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, anchor: str
) -> None:
    monkeypatch.setattr(hass.config_entries, "async_setup", AsyncMock(return_value=True))
    hass.states.async_set("zone.test", "0", {"latitude": 0, "longitude": 0})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == FlowResultType.FORM
    assert result["data_schema"] is not None
    assert result["data_schema"]({}) == basic()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], basic(anchor_kind=anchor)
    )
    if anchor != "home":
        assert result["step_id"] == "anchor"
        values: dict[str, Any] = (
            {"entity_id": "zone.test"} if anchor == "zone" else {"latitude": 0, "longitude": 0}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"], values)
    assert result["step_id"] == "fire"
    assert result["data_schema"] is not None
    assert result["data_schema"]({}) == fire()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], fire())
    assert result["step_id"] == "advanced"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], deepcopy(DEFAULTS["provider_pacing"])
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    validate(
        result["data"], json.loads(Path("contracts/integration-config.schema.json").read_text())
    )
    if anchor == "home":
        assert result["data"] == DEFAULTS
    duplicate = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert duplicate["type"] == FlowResultType.ABORT
    assert duplicate["reason"] == "single_instance_allowed"


@pytest.mark.parametrize(
    "changes",
    [
        {"aircraft_radius": 0},
        {"aircraft_radius": float("nan")},
        {"aircraft_radius": float("inf")},
        {"disk_cache_mib": 127},
        {"disk_cache_mib": 512.1},
        {"background_collection": "yes"},
        {"aircraft_provider": "unknown"},
        {"aircraft_interval_s": 1},
    ],
)
async def test_invalid_basic_inputs(hass: HomeAssistant, changes: dict[str, Any]) -> None:
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    result = await flow.async_step_user(basic(**changes))
    assert result["errors"] == {"base": "invalid_settings"}


@pytest.mark.parametrize(
    "anchor",
    [
        {"kind": "custom", "latitude": None, "longitude": 0},
        {"kind": "custom", "latitude": float("nan"), "longitude": 0},
        {"kind": "custom", "latitude": False, "longitude": 0},
        {"kind": "custom", "latitude": 91, "longitude": 0},
        {"kind": "zone", "entity_id": "zone.missing"},
    ],
)
async def test_invalid_anchor_resolver(hass: HomeAssistant, anchor: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        resolve_anchor(hass, anchor)


async def test_anchor_and_advanced_errors(hass: HomeAssistant) -> None:
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    await flow.async_step_user(basic(anchor_kind="custom"))
    result = await flow.async_step_anchor({"latitude": None, "longitude": 0})
    assert result["errors"] == {"base": "invalid_anchor"}
    await flow.async_step_anchor({"latitude": 0, "longitude": 0})
    for key in DEFAULTS["provider_pacing"]:
        pacing = deepcopy(DEFAULTS["provider_pacing"])
        pacing[key] = 0 if key.endswith("interval_s") else 100
        result = await flow.async_step_advanced(pacing)
        assert result["errors"] == {"base": "invalid_settings"}
    hass.config.latitude = float("nan")
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    result = await flow.async_step_user(basic())
    assert result["errors"] == {"base": "invalid_anchor"}


@pytest.mark.parametrize("unit,expected", [("km", 10000), ("mi", 16093.44), ("nmi", 18520)])
async def test_options_preserve_future_fields_units_and_reload(
    hass: HomeAssistant,
    entry: ConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
    unit: str,
    expected: float,
) -> None:
    data = {**dict(entry.data), "future": {"value": "keep"}}
    hass.config_entries.async_update_entry(entry, data=data)
    reload = AsyncMock(return_value=True)
    monkeypatch.setattr(hass.config_entries, "async_reload", reload)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "user"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        basic(
            aircraft_radius=10,
            aircraft_radius_unit=unit,
            aircraft_provider="adsb_lol",
            disk_cache_mib=128,
            background_collection=True,
        ),
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], fire())
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], deepcopy(DEFAULTS["provider_pacing"])
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["future"] == {"value": "keep"}
    assert entry.options["aircraft_radius_m"] == pytest.approx(expected)
    await hass.async_block_till_done()
    reload.assert_awaited_once_with(entry.entry_id)
    reopened = await hass.config_entries.options.async_init(entry.entry_id)
    reopened = await hass.config_entries.options.async_configure(
        reopened["flow_id"], {"next_step_id": "user"}
    )
    assert reopened["data_schema"] is not None
    assert reopened["data_schema"]({})["aircraft_radius"] == pytest.approx(10)


async def test_first_run_completes_without_a_map_key(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new installation signs up with FIRMS later, or never."""
    from custom_components.aviadilo import config_flow as module

    monkeypatch.setattr(hass.config_entries, "async_setup", AsyncMock(return_value=True))
    session, calls = status_session(StatusResponse())
    monkeypatch.setattr(module, "async_get_clientsession", lambda hass: session)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], basic())
    assert result["step_id"] == "fire"
    # The installer submits the step without touching the key field at all.
    omitted = {key: value for key, value in fire().items() if key != "firms_map_key"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], omitted)
    assert result["step_id"] == "advanced"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], deepcopy(DEFAULTS["provider_pacing"])
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert not calls
    assert result["data"]["firms_map_key"] == ""
    assert result["data"] == DEFAULTS
    validate(
        result["data"], json.loads(Path("contracts/integration-config.schema.json").read_text())
    )
    service = AviadiloService(hass, dict(result["data"]))
    await service.start()
    try:
        assert "fire" not in service.producers and service.fire_adapter is None
        assert "fire" not in service.tasks
        assert service.info()["capabilities"]["fire"] == []
    finally:
        await service.close()


@pytest.mark.parametrize("empty", ["", None])
async def test_an_empty_key_is_stored_as_the_feature_being_off(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, empty: str | None
) -> None:
    from custom_components.aviadilo import config_flow as module

    session, calls = status_session(StatusResponse())
    monkeypatch.setattr(module, "async_get_clientsession", lambda hass: session)
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    await flow.async_step_user(basic())
    result = await flow.async_step_fire(fire(firms_map_key=empty))
    assert result["step_id"] == "advanced"
    assert flow.form.value["firms_map_key"] == ""
    assert not calls


@pytest.mark.parametrize(
    "changes",
    [
        {"fire_radius": 501},
        {"fire_radius": 300, "fire_radius_unit": "nmi"},
        {"fire_radius": 0},
        {"fire_interval_s": 299},
        {"fire_interval_s": 86401},
        {"fire_sensor_window_h": 0},
        {"fire_sensor_window_h": 49},
        {"fire_sensor_min_confidence": "medium"},
        {"fire_radius_unit": "furlong"},
        {"firms_map_key": " padded "},
    ],
)
async def test_invalid_fire_inputs(hass: HomeAssistant, changes: dict[str, Any]) -> None:
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    await flow.async_step_user(basic())
    result = await flow.async_step_fire(fire(**changes))
    assert result["errors"] == {"base": "invalid_settings"}


@pytest.mark.parametrize(
    "response,accepted",
    [
        (StatusResponse(b'{"transaction_limit": 5000, "current_transactions": 3}'), True),
        (StatusResponse(b"Invalid MAP_KEY."), False),
        (StatusResponse(b"{}", 403), False),
        (StatusResponse(b'["not an object"]'), False),
        (TimeoutError(), True),
        (OSError("unreachable"), True),
    ],
)
async def test_map_key_is_verified_once_on_save(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    response: Any,
    accepted: bool,
) -> None:
    from custom_components.aviadilo import config_flow as module

    session, calls = status_session(response)
    monkeypatch.setattr(module, "async_get_clientsession", lambda hass: session)
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    await flow.async_step_user(basic())
    result = await flow.async_step_fire(fire(firms_map_key="SECRETKEY123"))
    assert len(calls) == 1
    assert "SECRETKEY123" not in calls[0][0]
    assert calls[0][1]["params"] == {"MAP_KEY": "SECRETKEY123"}
    assert "SECRETKEY123" not in caplog.text
    if accepted:
        assert result["step_id"] == "advanced"
        assert flow.form.value["firms_map_key"] == "SECRETKEY123"
    else:
        assert result["errors"] == {"base": "invalid_map_key"}


async def test_empty_map_key_never_calls_firms(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    from custom_components.aviadilo import config_flow as module

    session, calls = status_session(StatusResponse())
    monkeypatch.setattr(module, "async_get_clientsession", lambda hass: session)
    flow = AviadiloConfigFlow()
    flow.hass = hass
    flow.context = {"source": "user"}
    await flow.async_step_user(basic())
    result = await flow.async_step_fire(fire(fire_radius=100, fire_radius_unit="mi"))
    assert not calls and result["step_id"] == "advanced"
    assert flow.form.value["fire_radius_m"] == pytest.approx(160934.4)


async def test_options_menu_offers_the_fire_step(
    hass: HomeAssistant, entry: ConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hass.config_entries, "async_reload", AsyncMock(return_value=True))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["menu_options"] == ["user", "fire", "clear_cache"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "fire"}
    )
    assert result["step_id"] == "fire"
    assert result["data_schema"] is not None
    assert result["data_schema"]({}) == fire()
    changed = fire(fire_sensor_min_confidence="high", fire_sensor_window_h=6)
    # Clearing the field in options turns the feature back off.
    del changed["firms_map_key"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], changed)
    assert result["step_id"] == "advanced"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], deepcopy(DEFAULTS["provider_pacing"])
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options["fire_sensor_min_confidence"] == "high"
    assert entry.options["fire_sensor_window_h"] == 6
    assert entry.options["fire_radius_m"] == 250000
    assert entry.options["firms_map_key"] == ""


@pytest.mark.parametrize("confirm", [False, True])
async def test_cache_clear_requires_action_and_confirmation(
    hass: HomeAssistant, entry: ConfigEntry, monkeypatch: pytest.MonkeyPatch, confirm: bool
) -> None:
    service = AviadiloService(hass, deepcopy(DEFAULTS))
    await service.start()
    hass.data[DOMAIN] = service
    clear = AsyncMock()
    monkeypatch.setattr(service.cache, "clear", clear)
    before = dict(entry.options)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    clear.assert_not_called()
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "clear_cache"}
    )
    clear.assert_not_called()
    assert result["data_schema"] is not None
    assert result["data_schema"]({}) == {"confirm": False}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"confirm": confirm}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == ("cache_cleared" if confirm else "cache_clear_cancelled")
    assert clear.await_count == int(confirm)
    assert dict(entry.options) == before


async def test_clear_while_unloaded(hass: HomeAssistant, entry: ConfigEntry) -> None:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "clear_cache"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"confirm": True})
    assert result["reason"] == "integration_not_loaded"


async def test_older_options_fill_asset_defaults_and_keep_other_values(hass: HomeAssistant) -> None:
    from custom_components.aviadilo.config_flow import settings, validate_settings

    old = deepcopy(DEFAULTS)
    del old["provider_pacing"]["osm_min_interval_s"]
    del old["provider_pacing"]["photo_min_interval_s"]
    old["provider_pacing"]["adsb_fi_min_interval_s"] = 30
    result = settings(old, {})
    assert result["provider_pacing"]["osm_min_interval_s"] == 1
    assert result["provider_pacing"]["photo_min_interval_s"] == 2
    assert result["provider_pacing"]["adsb_fi_min_interval_s"] == 30
    validate_settings(hass, result)
    for key in ("osm_min_interval_s", "photo_min_interval_s"):
        bad = deepcopy(result)
        bad["provider_pacing"][key] = 3601
        with pytest.raises(ValueError):
            validate_settings(hass, bad)
        bad["provider_pacing"][key] = 3600
        validate_settings(hass, bad)
