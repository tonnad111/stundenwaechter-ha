"""Ruft den Stundenplan direkt bei WebUntis ab (Login über IServ) und meldet Änderungen.

Kein Stundenwächter-Server nötig: Stand und Änderungen liegen im HA-Speicher (.storage).
Intervall: Mo–Fr 6–17 Uhr wie eingestellt (Standard 10 min), sonst 30 min.
Lehnt IServ das Passwort ab, wird die Abfrage gestoppt (Neuanmeldung), damit IServ
den Zugang nicht wegen wiederholter Fehlversuche sperrt.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AuthError, DirectClient, StundenwaechterError, UnsupportedError, load_schools
from .const import (
    CHANGES_KEEP_DAYS, CONF_NOTIFY, CONF_ONLY_CANCEL, CONF_PASSWORD, CONF_PERSISTENT, CONF_SCAN_MIN,
    CONF_SCHOOL, CONF_USERNAME, CONF_WEEKS, DAYS_AHEAD, DEFAULT_SCAN_MIN, DEFAULT_WEEKS, DOMAIN, EVENT_CHANGE,
    MIN_WEEKS,
    OFF_SCAN_MIN, SCHOOL_HOURS, STORE_VERSION,
)
from .core.diff import diff
from .core.summary import TZ, _day, change_out, summary

_LOGGER = logging.getLogger(__name__)


@dataclass
class StundenwaechterData:
    state: dict
    timetable: dict
    new_changes: list[dict] = field(default_factory=list)


def interval_for(now, school_min: int) -> timedelta:
    start_h, end_h = SCHOOL_HOURS
    if now.weekday() < 5 and start_h <= now.hour < end_h:
        return timedelta(minutes=school_min)
    return timedelta(minutes=max(school_min, OFF_SCAN_MIN))


def days_ahead(lessons: list[dict], count: int = DAYS_AHEAD) -> list[dict]:
    """Heute und die folgenden Tage: Beginn, Ende, Stunden und Entfall je Tag."""
    today = datetime.now(TZ).date()
    return [_day(lessons, (today + timedelta(days=i)).isoformat()) for i in range(count)]


class StundenwaechterCoordinator(DataUpdateCoordinator[StundenwaechterData]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._school_min = int(entry.options.get(CONF_SCAN_MIN, DEFAULT_SCAN_MIN))
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=interval_for(dt_util.now(), self._school_min))
        self._store: Store[dict] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._saved: dict | None = None
        self._client: DirectClient | None = None
        self.school_name = entry.title

    async def _client_for_entry(self) -> DirectClient:
        if self._client is None:
            schools = await self.hass.async_add_executor_job(load_schools)
            school = schools.get(self.config_entry.data[CONF_SCHOOL])
            if school is None:
                raise UpdateFailed("Schule nicht mehr im Katalog – Integration bitte neu einrichten")
            self.school_name = school.name
            self._client = DirectClient(school, self.config_entry.data[CONF_USERNAME],
                                        self.config_entry.data[CONF_PASSWORD])
        return self._client

    async def _async_update_data(self) -> StundenwaechterData:
        if self._saved is None:
            self._saved = await self._store.async_load() or {}
        client = await self._client_for_entry()
        # mindestens 2 Wochen, damit die nächsten 7 Tage immer abgedeckt sind
        weeks = max(MIN_WEEKS, int(self.config_entry.options.get(CONF_WEEKS, DEFAULT_WEEKS)))
        try:
            start, end, lessons, homeworks = await self.hass.async_add_executor_job(client.fetch, weeks)
        except AuthError as err:
            self._client = None
            raise ConfigEntryAuthFailed(f"IServ hat das Passwort abgelehnt: {err}") from err
        except UnsupportedError as err:
            self._client = None
            raise ConfigEntryAuthFailed(str(err)) from err
        except StundenwaechterError as err:
            self._client = None   # nächste Runde mit frischer Sitzung
            raise UpdateFailed(f"IServ/WebUntis nicht erreichbar: {err}") from err
        finally:
            self.update_interval = interval_for(dt_util.now(), self._school_min)

        now = time.time()
        old = self._saved.get("snapshot")
        changes: list[dict] = [c for c in self._saved.get("changes", [])
                               if c["created"] >= now - CHANGES_KEEP_DAYS * 86400]
        next_id = int(self._saved.get("next_id", 1))
        new: list[dict] = []
        if old is not None:
            for c in diff(old, lessons, start, end):
                new.append({"id": next_id, "created": now, "kind": c.kind, "date": c.lesson["date"],
                            "start": c.lesson["start"], "subject": c.lesson["subject"], "detail": c.detail})
                next_id += 1
        changes.extend(new)
        snapshot = {"start": start.isoformat(), "end": end.isoformat(),
                    "lessons": {k: v.to_dict() for k, v in lessons.items()},
                    "homeworks": [h.to_dict() for h in homeworks]}
        self._saved = {"snapshot": snapshot, "changes": changes, "next_id": next_id, "last_check": now}
        await self._store.async_save(self._saved)

        state = summary(snapshot, {"status": "ok", "last_check": now}, self.school_name, changes)
        timetable = {"start": snapshot["start"], "end": snapshot["end"],
                     "lessons": sorted(snapshot["lessons"].values(), key=lambda l: (l["date"], l["start"])),
                     "homeworks": snapshot["homeworks"]}
        state["days"] = days_ahead(timetable["lessons"])
        out = [change_out(c) for c in new]
        if out:
            await self._announce(out)
        return StundenwaechterData(state=state, timetable=timetable, new_changes=out)

    async def async_remove_store(self) -> None:
        await self._store.async_remove()

    async def _announce(self, changes: list[dict]) -> None:
        opts = self.config_entry.options
        for c in changes:
            self.hass.bus.async_fire(EVENT_CHANGE, {
                "entry_id": self.config_entry.entry_id, "school": self.school_name,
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
