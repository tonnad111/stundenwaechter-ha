"""Kalender-Entität: alle Stunden aus /api/ha/v1/timetable, Entfall im Titel markiert."""
from __future__ import annotations

import re
from datetime import date, datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import StundenwaechterConfigEntry
from .entity import StundenwaechterEntity

_SEK = re.compile(r"\s*Sek\.?\s*(I{1,2}|\d)\s*$", re.I)


async def async_setup_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([StundenwaechterCalendar(entry.runtime_data)])


def _cancelled(l: dict) -> bool:
    return l.get("status") == "CANCELLED" or "studierzeit" in (l.get("text") or "").lower()


def _event(l: dict) -> CalendarEvent:
    tz = dt_util.get_default_time_zone()
    d = date.fromisoformat(l["date"])
    start = datetime.combine(d, datetime.strptime(l["start"], "%H:%M").time(), tz)
    end = datetime.combine(d, datetime.strptime(l["end"], "%H:%M").time(), tz)
    title = _SEK.sub("", l.get("subject_long") or "") or l["subject"]
    if _cancelled(l):
        title = f"Entfällt: {title}"
    elif l.get("kind") == "EXAM":
        title = f"Prüfung: {title}"
    elif l.get("status") == "CHANGED":
        title = f"Vertretung: {title}"
    desc = [", ".join(l.get("teachers") or []) or ""]
    if l.get("removed_teachers"):
        desc.append("statt " + ", ".join(l["removed_teachers"]))
    for extra in (l.get("text"), l.get("notes")):
        if extra:
            desc.append(extra)
    return CalendarEvent(start=start, end=end, summary=title,
                         location=", ".join(l.get("rooms") or []) or None,
                         description="\n".join(x for x in desc if x) or None,
                         uid=f"{l['date']}-{l['start']}-{l['subject']}")


class StundenwaechterCalendar(StundenwaechterEntity, CalendarEntity):
    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "timetable")

    def _events(self) -> list[CalendarEvent]:
        lessons = self.coordinator.data.timetable.get("lessons", [])
        return sorted((_event(l) for l in lessons), key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        return next((e for e in self._events() if e.end > now), None)

    async def async_get_events(self, hass: HomeAssistant, start_date: datetime,
                               end_date: datetime) -> list[CalendarEvent]:
        return [e for e in self._events() if e.end > start_date and e.start < end_date]
