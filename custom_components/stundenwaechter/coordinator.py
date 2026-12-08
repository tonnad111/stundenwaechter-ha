"""Fragt den Server periodisch ab und meldet neue Änderungen in Home Assistant."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AuthError, StundenwaechterApi, StundenwaechterError
from .const import (
    CONF_NOTIFY, CONF_ONLY_CANCEL, CONF_PERSISTENT, CONF_SCAN_MIN, DEFAULT_SCAN_MIN, DOMAIN,
    EVENT_CHANGE, STORE_VERSION,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class StundenwaechterData:
    state: dict
    timetable: dict
    new_changes: list[dict] = field(default_factory=list)


class StundenwaechterCoordinator(DataUpdateCoordinator[StundenwaechterData]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: StundenwaechterApi) -> None:
        minutes = entry.options.get(CONF_SCAN_MIN, DEFAULT_SCAN_MIN)
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(minutes=minutes))
        self.api = api
        # merkt sich die letzte gemeldete Änderung über Neustarts hinweg
        self._store: Store[dict] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._last_id: int | None = None

    async def _async_update_data(self) -> StundenwaechterData:
        if self._last_id is None:
            stored = await self._store.async_load() or {}
            self._last_id = stored.get("last_change_id")
        try:
            state = await self.api.state()
            timetable = await self.api.timetable()
            changes = await self.api.changes(self._last_id or 0)
        except AuthError as err:
            raise ConfigEntryAuthFailed("Schlüssel ungültig – bitte neu eingeben") from err
        except StundenwaechterError as err:
            raise UpdateFailed(f"Stundenwächter-Server nicht erreichbar: {err}") from err

        new: list[dict] = []
        if changes:
            newest = max(c["id"] for c in changes)
            if self._last_id is None:
                _LOGGER.debug("Erster Lauf: %d bestehende Änderungen werden nicht gemeldet", len(changes))
            else:
                new = changes
            self._last_id = newest
            await self._store.async_save({"last_change_id": newest})
        elif self._last_id is None:
            self._last_id = 0
            await self._store.async_save({"last_change_id": 0})

        if new:
            await self._announce(new, state.get("school") or "Stundenwächter")
        return StundenwaechterData(state=state, timetable=timetable, new_changes=new)

    async def _announce(self, changes: list[dict], school: str) -> None:
        opts = self.config_entry.options
        for c in changes:
            self.hass.bus.async_fire(EVENT_CHANGE, {
                "entry_id": self.config_entry.entry_id, "school": school,
                **{k: c.get(k) for k in ("id", "kind", "kind_text", "cancellation", "date", "start",
                                         "subject", "detail", "message")},
            })

        shown = [c for c in changes if c.get("cancellation")] if opts.get(CONF_ONLY_CANCEL) else changes
        if not shown:
            return
        cancels = sum(1 for c in shown if c.get("cancellation"))
        if cancels == len(shown):
            title = f"Stundenwächter: {cancels}× Entfall"
        else:
            title = f"Stundenwächter: {len(shown)} Änderung{'en' if len(shown) != 1 else ''}"
        message = "\n".join(c.get("message", "") for c in shown)

        for target in opts.get(CONF_NOTIFY, []):
            domain, _, service = target.partition(".")
            if domain != "notify" or not self.hass.services.has_service("notify", service):
                _LOGGER.warning("Benachrichtigungsdienst %s nicht gefunden", target)
                continue
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message}, blocking=False)

        if opts.get(CONF_PERSISTENT, True):
            persistent_notification.async_create(
                self.hass, message, title=title, notification_id=f"{DOMAIN}_{changes[-1]['id']}")
