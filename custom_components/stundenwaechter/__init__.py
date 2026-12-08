"""Stundenwächter: Stundenplan, Entfall und Hausaufgaben aus WebUntis in Home Assistant."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import StundenwaechterApi
from .const import CONF_KEY, CONF_URL
from .coordinator import StundenwaechterCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.CALENDAR]

type StundenwaechterConfigEntry = ConfigEntry[StundenwaechterCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> bool:
    api = StundenwaechterApi(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_KEY])
    coordinator = StundenwaechterCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def _reload_on_options(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
