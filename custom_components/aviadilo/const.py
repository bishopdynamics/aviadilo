"""Shared defaults matching the frozen integration configuration contract."""

from typing import Any

DOMAIN = "aviadilo"
VERSION = "0.3.0-dev.2"
HEARTBEAT_SECONDS = 20
LEASE_SECONDS = 60
MEMORY_BYTES = 64 * 1024 * 1024
# Suomi NPP is deliberately absent; NASA ends its product delivery 2026-11-01.
FIRE_SOURCES = ("VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT")
FIRE_KEY_MESSAGE = "Add a NASA FIRMS MAP_KEY in the Aviadilo integration options"
FIRE_SIGNAL = "aviadilo_fire_updated"
DEFAULTS: dict[str, Any] = {
    "schema_version": 1,
    "anchor": {"kind": "home"},
    "aircraft_provider": "adsb_fi",
    "aircraft_radius_m": 50000,
    "aircraft_interval_s": 10,
    "disk_cache_mib": 512,
    "background_collection": False,
    "provider_pacing": {
        "adsb_fi_min_interval_s": 2,
        "adsb_lol_min_interval_s": 10,
        "rainviewer_requests_per_minute": 50,
        "noaa_requests_per_minute": 30,
        "dwd_requests_per_minute": 10,
        "osm_min_interval_s": 1,
        "photo_min_interval_s": 2,
        "nasa_firms_min_interval_s": 10,
    },
    "aircraft_radius_unit": "km",
    "firms_map_key": "",
    "fire_radius_m": 250000,
    "fire_radius_unit": "km",
    "fire_interval_s": 900,
    "fire_sensor_window_h": 24,
    "fire_sensor_min_confidence": "nominal",
}
