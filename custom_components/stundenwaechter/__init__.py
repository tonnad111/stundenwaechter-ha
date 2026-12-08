"""Stundenwächter: Stundenplan, Entfall und Hausaufgaben aus WebUntis in Home Assistant.

Ab 2.0.0 meldet sich Home Assistant selbst über IServ bei WebUntis an – ohne
Stundenwächter-Server.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN
from .coordinator import StundenwaechterCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.CALENDAR]

type StundenwaechterConfigEntry = ConfigEntry[StundenwaechterCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> bool:
    coordinator = StundenwaechterCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def _reload_on_options(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Gespeicherten Stundenplan-Stand löschen."""
    from homeassistant.helpers.storage import Store
    from .const import STORE_VERSION
    await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """1.x (Server + Lese-Schlüssel) lässt sich nicht übernehmen: Es fehlen Schule und Login."""
    if entry.version == 1:
        _LOGGER.error("Stundenwächter 2.0 braucht keinen Server mehr. Bitte den alten Eintrag "
                      "„%s“ löschen und die Integration neu mit Schule und IServ-Login einrichten.", entry.title)
        ir.async_create_issue(
            hass, DOMAIN, f"migrate_{entry.entry_id}", is_fixable=False, severity=ir.IssueSeverity.ERROR,
            translation_key="reconfigure_v2", translation_placeholders={"title": entry.title})
        return False
    return True
