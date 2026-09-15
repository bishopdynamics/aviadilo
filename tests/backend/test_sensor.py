"""Fire sensors over a synthetic shared snapshot; no upstream requests are made."""

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.aviadilo.const import DEFAULTS, DOMAIN, FIRE_SIGNAL
from custom_components.aviadilo.sensor import (
    FireHotspotCount,
    NearestFireHotspot,
    NewestFireDetection,
    async_setup_entry,
)
from custom_components.aviadilo.service import AviadiloService

KEY = "SECRETKEY123"
FETCHED = "2026-09-15T18:00:00Z"
ANCHOR = (34.1, -117.72)


def hotspot(identity: str, **changes: Any) -> dict[str, Any]:
    record = {
        "id": f"nasa_firms:{identity}",
        "latitude": 34.2,
        "longitude": -117.72,
        "acquired": "2026-09-15T17:00:00Z",
        "age_s": 3600.0,
        "satellite": "N20",
        "confidence": "high",
        "tier": "nrt",
        "frp_mw": 12.5,
        "bright_ti4_k": 331.2,
        "bright_ti5_k": 295.4,
        "scan_km": 0.39,
        "track_km": 0.36,
        "daynight": "D",
    }
    record.update(changes)
    return record


NEAR = hotspot("near")
OLD = hotspot(
    "old", latitude=34.15, acquired="2026-09-13T20:00:00Z", age_s=165600.0, confidence="nominal"
)
FAR_AND_WEAK = hotspot(
    "weak",
    latitude=35.0,
    acquired="2026-09-15T17:30:00Z",
    age_s=1800.0,
    confidence="low",
    satellite="N21",
    tier="urt",
    frp_mw=None,
)
SNAPSHOT = {
    "kind": "fire-hotspots",
    "provider": "nasa_firms",
    "fetched_at": FETCHED,
    "window_start": "2026-09-13T18:00:00Z",
    "sources": ["VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"],
    "records": [NEAR, OLD, FAR_AND_WEAK],
    "truncated": False,
}


def service_for(hass: HomeAssistant, **changes: Any) -> AviadiloService:
    hass.config.latitude, hass.config.longitude = ANCHOR
    config = deepcopy(DEFAULTS)
    config.update({"firms_map_key": KEY, **changes})
    return AviadiloService(hass, config)


def entities(service: AviadiloService, entry_id: str = "entry") -> list[Any]:
    return [
        FireHotspotCount(service, entry_id),
        NearestFireHotspot(service, entry_id),
        NewestFireDetection(service, entry_id),
    ]


class Entry:
    """Only the two attributes the sensor platform reads from a config entry."""

    def __init__(self, service: AviadiloService) -> None:
        self.runtime_data = service
        self.entry_id = "entry"


async def added(hass: HomeAssistant, entity: Any, writes: list[Any]) -> Any:
    entity.hass = hass
    entity.async_write_ha_state = lambda: writes.append(entity.native_value)
    await entity.async_added_to_hass()
    return entity


async def test_entities_are_created_only_with_a_map_key(hass: HomeAssistant) -> None:
    added_entities: list[Any] = []
    await async_setup_entry(
        hass, cast(Any, Entry(service_for(hass))), cast(Any, added_entities.extend)
    )
    assert [type(entity).__name__ for entity in added_entities] == [
        "FireHotspotCount",
        "NearestFireHotspot",
        "NewestFireDetection",
    ]
    assert [entity.unique_id for entity in added_entities] == [
        "entry_fire_hotspots",
        "entry_nearest_fire_hotspot",
        "entry_newest_fire_detection",
    ]
    device = added_entities[0].device_info
    assert device["identifiers"] == {(DOMAIN, "entry")}
    assert device["name"] == "Aviadilo" and device["manufacturer"] == "Aviadilo"
    assert all(entity.has_entity_name for entity in added_entities)
    assert [entity.translation_key for entity in added_entities] == [
        "fire_hotspots",
        "nearest_fire_hotspot",
        "newest_fire_detection",
    ]
    without: list[Any] = []
    await async_setup_entry(
        hass,
        cast(Any, Entry(service_for(hass, firms_map_key=""))),
        cast(Any, without.extend),
    )
    assert not without


async def test_states_and_attributes_from_a_snapshot(hass: HomeAssistant) -> None:
    service = service_for(hass)
    service.fire_snapshot = deepcopy(SNAPSHOT)
    service.product_states["fire"] = "current"
    count, nearest, newest = entities(service)
    assert count.available and count.native_value == 1
    assert count.state_class == SensorStateClass.MEASUREMENT
    attributes = count.extra_state_attributes
    assert attributes["newest_acquired"] == NEAR["acquired"]
    assert attributes["oldest_acquired"] == NEAR["acquired"]
    assert attributes["window_h"] == 24 and attributes["min_confidence"] == "nominal"
    assert attributes["sources"] == SNAPSHOT["sources"]
    assert attributes["truncated"] is False and attributes["raw_detections"] == 3
    assert attributes["fetched_at"] == FETCHED
    assert nearest.device_class == SensorDeviceClass.DISTANCE
    assert nearest.native_unit_of_measurement == UnitOfLength.KILOMETERS
    assert nearest.native_value == pytest.approx(11.1, abs=0.1)
    assert nearest.extra_state_attributes["bearing_deg"] == pytest.approx(0, abs=0.1)
    assert nearest.extra_state_attributes["confidence"] == "high"
    assert nearest.extra_state_attributes["satellite"] == "N20"
    assert nearest.extra_state_attributes["tier"] == "nrt"
    assert nearest.extra_state_attributes["frp_mw"] == 12.5
    assert newest.device_class == SensorDeviceClass.TIMESTAMP
    assert newest.native_value == datetime(2026, 9, 15, 17, 0, tzinfo=UTC)
    assert newest.extra_state_attributes["distance_km"] == pytest.approx(11.1, abs=0.1)


async def test_window_and_confidence_filters_widen_the_selection(hass: HomeAssistant) -> None:
    service = service_for(hass, fire_sensor_window_h=48, fire_sensor_min_confidence="any")
    service.fire_snapshot = deepcopy(SNAPSHOT)
    service.product_states["fire"] = "current"
    count, nearest, newest = entities(service)
    assert count.native_value == 3
    assert count.extra_state_attributes["newest_acquired"] == FAR_AND_WEAK["acquired"]
    assert count.extra_state_attributes["oldest_acquired"] == OLD["acquired"]
    assert nearest.extra_state_attributes["latitude"] == OLD["latitude"]
    assert newest.native_value == datetime(2026, 9, 15, 17, 30, tzinfo=UTC)
    assert newest.extra_state_attributes["satellite"] == "N21"
    assert newest.extra_state_attributes["frp_mw"] is None
    strict = service_for(hass, fire_sensor_min_confidence="high")
    strict.fire_snapshot = deepcopy(SNAPSHOT)
    strict.product_states["fire"] = "current"
    assert entities(strict)[0].native_value == 1


async def test_radius_excludes_a_detection_outside_the_saved_circle(hass: HomeAssistant) -> None:
    service = service_for(hass, fire_radius_m=5000, fire_sensor_min_confidence="any")
    service.fire_snapshot = deepcopy(SNAPSHOT)
    service.product_states["fire"] = "current"
    count, nearest, newest = entities(service)
    assert count.native_value == 0
    assert nearest.native_value is None and newest.native_value is None
    assert nearest.extra_state_attributes == {} and newest.extra_state_attributes == {}


async def test_zero_records_leaves_the_derived_sensors_unknown(hass: HomeAssistant) -> None:
    service = service_for(hass)
    service.fire_snapshot = {**deepcopy(SNAPSHOT), "records": []}
    service.product_states["fire"] = "current"
    count, nearest, newest = entities(service)
    assert count.native_value == 0
    assert count.extra_state_attributes["newest_acquired"] is None
    assert count.extra_state_attributes["oldest_acquired"] is None
    assert nearest.native_value is None and newest.native_value is None


@pytest.mark.parametrize(
    "state,snapshot,expected",
    [
        (None, None, False),
        ("current", SNAPSHOT, True),
        ("unavailable", SNAPSHOT, False),
        ("configuration_required", SNAPSHOT, False),
        ("current", None, False),
    ],
)
async def test_availability_follows_the_product_state(
    hass: HomeAssistant, state: str | None, snapshot: dict[str, Any] | None, expected: bool
) -> None:
    service = service_for(hass)
    service.fire_snapshot = deepcopy(snapshot) if snapshot else None
    if state:
        service.product_states["fire"] = state
    for entity in entities(service):
        assert entity.available is expected
        # A retained snapshot still computes a value; HA hides it while the
        # product itself is unavailable.
        if snapshot is None:
            assert entity.native_value is None


async def test_dispatcher_updates_reach_every_entity_until_removal(hass: HomeAssistant) -> None:
    service = service_for(hass)
    service.product_states["fire"] = "current"
    writes: list[Any] = []
    connected = [await added(hass, entity, writes) for entity in entities(service)]
    service.fire_snapshot = deepcopy(SNAPSHOT)
    async_dispatcher_send(hass, FIRE_SIGNAL)
    await hass.async_block_till_done()
    assert len(writes) == 3 and writes[0] == 1
    for entity in connected:
        await entity.async_will_remove_from_hass()
    async_dispatcher_send(hass, FIRE_SIGNAL)
    await hass.async_block_till_done()
    assert len(writes) == 3


async def test_a_real_publication_drives_the_sensors(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    service = service_for(hass)
    service.entry_id = entry.entry_id
    await service.start()
    writes: list[Any] = []
    try:
        connected = [await added(hass, entity, writes) for entity in entities(service)]
        payload = {key: value for key, value in SNAPSHOT.items() if key != "kind"}
        assert service.publish(service.capture("fire"), {"kind": "fire-hotspots", **payload})
        service.fire_snapshot = service.snapshots[service._snapshot_key("fire", None)]
        service.fire_changed()
        await hass.async_block_till_done()
        assert writes and connected[0].native_value == 1
        assert service.diagnostics()["fire"]["records"] == 3
    finally:
        await service.close()
