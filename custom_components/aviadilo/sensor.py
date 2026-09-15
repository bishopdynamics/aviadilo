"""Fire-awareness sensors fed by the shared FIRMS snapshot; no per-pixel entities.

FIRMS reports heat, not confirmed wildfires. These entities exist so automations
can react to nearby detections; they are never evacuation guidance.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .config_flow import resolve_anchor
from .const import DOMAIN, FIRE_SIGNAL
from .models import Hotspot
from .providers.nasa_firms import CONFIDENCE_RANK, bearing_deg, distance_m
from .service import AviadiloService

if TYPE_CHECKING:
    from . import AviadiloConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AviadiloConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Entities exist only with a MAP_KEY; an options change reloads the entry."""
    service: AviadiloService = entry.runtime_data
    if not service.config["firms_map_key"]:
        return
    async_add_entities(
        [
            FireHotspotCount(service, entry.entry_id),
            NearestFireHotspot(service, entry.entry_id),
            NewestFireDetection(service, entry.entry_id),
        ]
    )


class FireSensor(SensorEntity):
    """Shared filtering: sensor window, minimum confidence and the fire radius."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    key = ""

    def __init__(self, service: AviadiloService, entry_id: str) -> None:
        self.service = service
        self._attr_unique_id = f"{entry_id}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="Aviadilo", manufacturer="Aviadilo"
        )
        self._unsubscribe: Callable[[], None] | None = None

    async def async_added_to_hass(self) -> None:
        self._unsubscribe = async_dispatcher_connect(self.hass, FIRE_SIGNAL, self._updated)

    async def async_will_remove_from_hass(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

    @callback
    def _updated(self) -> None:
        self.async_write_ha_state()

    @property
    def snapshot(self) -> dict[str, Any] | None:
        return self.service.fire_snapshot

    @property
    def available(self) -> bool:
        state = self.service.product_states.get("fire")
        return self.snapshot is not None and state not in (
            "unavailable",
            "configuration_required",
        )

    def anchor(self) -> tuple[float, float] | None:
        try:
            return resolve_anchor(self.service.hass, self.service.config["anchor"])
        except ValueError:
            return None

    def selected(self) -> list[Hotspot]:
        """Filtered newest first; the snapshot is already clipped to the radius."""
        snapshot = self.snapshot
        if snapshot is None:
            return []
        config = self.service.config
        window = float(config["fire_sensor_window_h"]) * 3600
        floor = CONFIDENCE_RANK.get(config["fire_sensor_min_confidence"], -1)
        anchor = self.anchor()
        records = [
            record
            for record in snapshot["records"]
            if record["age_s"] <= window and CONFIDENCE_RANK[record["confidence"]] >= floor
        ]
        if anchor is not None:
            radius = config["fire_radius_m"]
            records = [
                record
                for record in records
                if distance_m(anchor[0], anchor[1], record["latitude"], record["longitude"])
                <= radius + 1e-6
            ]
        return sorted(records, key=lambda record: record["acquired"], reverse=True)

    def geometry(self, record: Hotspot) -> tuple[float | None, float | None]:
        anchor = self.anchor()
        if anchor is None:
            return None, None
        return (
            distance_m(anchor[0], anchor[1], record["latitude"], record["longitude"]) / 1000,
            bearing_deg(anchor[0], anchor[1], record["latitude"], record["longitude"]),
        )


class FireHotspotCount(FireSensor):
    key = "fire_hotspots"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "hotspots"

    @property
    def native_value(self) -> int | None:
        return None if self.snapshot is None else len(self.selected())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        snapshot = self.snapshot
        if snapshot is None:
            return {}
        config = self.service.config
        records = self.selected()
        acquired = [record["acquired"] for record in records]
        return {
            "newest_acquired": acquired[0] if acquired else None,
            "oldest_acquired": acquired[-1] if acquired else None,
            "window_h": config["fire_sensor_window_h"],
            "min_confidence": config["fire_sensor_min_confidence"],
            "sources": list(snapshot["sources"]),
            "truncated": snapshot["truncated"],
            "raw_detections": len(snapshot["records"]),
            "fetched_at": snapshot["fetched_at"],
        }


class NearestFireHotspot(FireSensor):
    key = "nearest_fire_hotspot"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_suggested_display_precision = 1

    def _nearest(self) -> tuple[Hotspot, float, float] | None:
        anchor = self.anchor()
        if anchor is None:
            return None
        measured = [
            (
                record,
                distance_m(anchor[0], anchor[1], record["latitude"], record["longitude"]) / 1000,
                bearing_deg(anchor[0], anchor[1], record["latitude"], record["longitude"]),
            )
            for record in self.selected()
        ]
        return min(measured, key=lambda item: item[1]) if measured else None

    @property
    def native_value(self) -> float | None:
        found = self._nearest()
        return None if found is None else round(found[1], 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self._nearest()
        if found is None:
            return {}
        record, kilometres, bearing = found
        return {
            "latitude": record["latitude"],
            "longitude": record["longitude"],
            "bearing_deg": round(bearing, 1),
            "acquired": record["acquired"],
            "age_s": record["age_s"],
            "confidence": record["confidence"],
            "frp_mw": record["frp_mw"],
            "satellite": record["satellite"],
            "tier": record["tier"],
            "distance_km": round(kilometres, 1),
        }


class NewestFireDetection(FireSensor):
    key = "newest_fire_detection"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def _newest(self) -> Hotspot | None:
        records = self.selected()
        return records[0] if records else None

    @property
    def native_value(self) -> datetime | None:
        record = self._newest()
        if record is None:
            return None
        return datetime.fromisoformat(record["acquired"].replace("Z", "+00:00")).astimezone(UTC)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        record = self._newest()
        if record is None:
            return {}
        kilometres, bearing = self.geometry(record)
        return {
            "latitude": record["latitude"],
            "longitude": record["longitude"],
            "distance_km": None if kilometres is None else round(kilometres, 1),
            "bearing_deg": None if bearing is None else round(bearing, 1),
            "confidence": record["confidence"],
            "frp_mw": record["frp_mw"],
            "satellite": record["satellite"],
            "tier": record["tier"],
        }
