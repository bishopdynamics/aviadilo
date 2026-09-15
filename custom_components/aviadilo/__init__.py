"""Aviadilo shared aircraft/weather service and bundled card lifecycle."""

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .assets import register as register_assets
from .config_flow import settings, validate_settings
from .const import DOMAIN
from .http import register as register_http
from .service import AviadiloService
from .static import async_register, async_unregister
from .websocket import register as register_websocket

type AviadiloConfigEntry = ConfigEntry[AviadiloService]

PLATFORMS = [Platform.SENSOR]


async def _async_platforms(hass: HomeAssistant, entry: AviadiloConfigEntry) -> None:
    """Forward entity platforms from inside HA's own entry setup.

    The config-entry API only permits forwarding while an entry is being set up,
    a window HA marks by holding the entry setup lock. Direct callers outside
    that lifecycle (unit tests of the runtime) get the service without entities.
    """
    if entry.setup_lock.locked():
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_setup_entry(hass: HomeAssistant, entry: AviadiloConfigEntry) -> bool:
    lock = hass.data.setdefault("aviadilo_setup_lock", asyncio.Lock())
    async with lock:
        return await _async_setup_entry(hass, entry)


async def _async_setup_entry(hass: HomeAssistant, entry: AviadiloConfigEntry) -> bool:
    if DOMAIN in hass.data:
        raise ConfigEntryError("Only one Aviadilo integration entry is supported")
    config = settings(dict(entry.data), dict(entry.options))
    try:
        validate_settings(hass, config)
    except (ValueError, TypeError, KeyError) as error:
        raise ConfigEntryError(
            "Invalid Aviadilo settings or unavailable location anchor"
        ) from error
    service = AviadiloService(hass, config)
    service.entry_id = entry.entry_id
    try:
        await service.start()
        await async_register(hass)
        register_websocket(hass)
        register_http(hass)
        register_assets(hass, lambda: hass.data.get(DOMAIN))
    except BaseException:
        await service.close()
        raise
    entry.runtime_data = service
    hass.data[DOMAIN] = service
    try:
        await _async_platforms(hass, entry)
    except BaseException:
        hass.data.pop(DOMAIN, None)
        await service.close()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AviadiloConfigEntry) -> bool:
    lock = hass.data.setdefault("aviadilo_setup_lock", asyncio.Lock())
    async with lock:
        unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        await entry.runtime_data.close()
        if hass.data.get(DOMAIN) is entry.runtime_data:
            async_unregister(hass)
            del hass.data[DOMAIN]
    return unloaded
