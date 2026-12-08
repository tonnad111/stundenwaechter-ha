"""Sensoren aus der Stundenplan-Zusammenfassung (core/summary.py)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import StundenwaechterConfigEntry
from .entity import StundenwaechterEntity


def _lesson_label(l: dict | None) -> str | None:
    if not l:
        return None
    rooms = ", ".join(l.get("rooms") or [])
    return f"{l['start']} {l['title']}" + (f" ({rooms})" if rooms else "")


def _ts(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _day(s: dict, i: int) -> dict:
    days = s.get("days") or []
    return days[i] if i < len(days) else {"date": None, "weekday": None, "lessons": 0, "cancelled": 0,
                                         "start": None, "end": None, "items": []}


def _ja_nein(v: bool) -> str:
    return "Ja" if v else "Nein"


def _day_value(d: dict) -> str:
    return f"{d['start']}–{d['end']}" if d["start"] else "frei"


def _day_attrs(d: dict) -> dict:
    def line(l: dict) -> str:
        rooms = ", ".join(l.get("rooms") or [])
        prefix = "Entfällt: " if l["cancelled"] else ("Prüfung: " if l.get("exam") else "")
        return f"{l['start']}–{l['end']} {prefix}{l['title']}" + (f" ({rooms})" if rooms and not l["cancelled"] else "")
    return {
        "datum": d["date"], "wochentag": d["weekday"], "beginn": d["start"], "ende": d["end"],
        "stunden_anzahl": d["lessons"], "entfall": _ja_nein(d["cancelled"] > 0), "entfall_anzahl": d["cancelled"],
        "stunden": [line(l) for l in d["items"]],
    }


def _cancelled_lines(d: dict) -> list[str]:
    return [f"{l['start']} {l['title']}" + (f" ({l['text']})" if l.get("text") else "")
            for l in d["items"] if l["cancelled"]]


@dataclass(frozen=True, kw_only=True)
class SWSensor(SensorEntityDescription):
    value: Callable[[dict], Any]
    attrs: Callable[[dict], dict] | None = None


SENSORS: tuple[SWSensor, ...] = (
    SWSensor(key="cancelled_today", icon="mdi:calendar-remove", state_class="measurement",
             value=lambda s: s["cancelled_today"],
             attrs=lambda s: {"stunden": [f"{l['start']} {l['title']}" for l in (s.get("today") or {}).get("items", [])
                                          if l["cancelled"]]}),
    SWSensor(key="cancelled_next_day", icon="mdi:calendar-arrow-right", state_class="measurement",
             value=lambda s: s["cancelled_next_day"],
             attrs=lambda s: {"datum": s.get("next_day"),
                              "stunden": [f"{l['start']} {l['title']}" for l in (s.get("next") or {}).get("items", [])
                                          if l["cancelled"]]}),
    SWSensor(key="cancelled_upcoming", icon="mdi:calendar-alert", state_class="measurement",
             value=lambda s: s["cancelled_upcoming"],
             attrs=lambda s: {"stunden": [f"{l['date']} {l['start']} {l['title']}"
                                          + (f" ({l['text']})" if l.get("text") else "")
                                          for l in s.get("cancelled_list", [])]}),
    SWSensor(key="school_start_today", icon="mdi:clock-start", value=lambda s: s["school_start_today"] or "frei"),
    SWSensor(key="school_end_today", icon="mdi:clock-end", value=lambda s: s["school_end_today"] or "frei"),
    SWSensor(key="school_start_tomorrow", icon="mdi:clock-start", value=lambda s: _day(s, 1)["start"] or "frei",
             attrs=lambda s: {"datum": _day(s, 1)["date"]}),
    SWSensor(key="school_end_tomorrow", icon="mdi:clock-end", value=lambda s: _day(s, 1)["end"] or "frei",
             attrs=lambda s: {"datum": _day(s, 1)["date"]}),
    SWSensor(key="cancellation_today_text", icon="mdi:calendar-remove",
             value=lambda s: _ja_nein(_day(s, 0)["cancelled"] > 0),
             attrs=lambda s: {"datum": _day(s, 0)["date"], "stunden": _cancelled_lines(_day(s, 0))}),
    SWSensor(key="cancellation_tomorrow_text", icon="mdi:calendar-arrow-right",
             value=lambda s: _ja_nein(_day(s, 1)["cancelled"] > 0),
             attrs=lambda s: {"datum": _day(s, 1)["date"], "stunden": _cancelled_lines(_day(s, 1))}),
    SWSensor(key="cancellation_week_text", icon="mdi:calendar-alert",
             value=lambda s: _ja_nein(any(d["cancelled"] for d in s.get("days") or [])),
             attrs=lambda s: {"tage": {d["date"]: _cancelled_lines(d) for d in s.get("days") or []
                                       if d["cancelled"]}}),
    *(SWSensor(key=f"day_{i}", icon="mdi:calendar-today" if i == 0 else "mdi:calendar",
               value=lambda s, i=i: _day_value(_day(s, i)),
               attrs=lambda s, i=i: _day_attrs(_day(s, i)))
      for i in range(7)),
    SWSensor(key="school_start_next_day", icon="mdi:alarm",
             value=lambda s: s["school_start_next_day"] or "frei",
             attrs=lambda s: {"datum": s.get("next_day")}),
    SWSensor(key="next_lesson", icon="mdi:school", value=lambda s: _lesson_label(s.get("next_lesson")) or "frei",
             attrs=lambda s: dict(s["next_lesson"]) if s.get("next_lesson") else {}),
    SWSensor(key="homework_open", icon="mdi:book-open-variant", state_class="measurement",
             value=lambda s: s["homework_open"],
             attrs=lambda s: {"aufgaben": [f"{h['due']} {h['subject']}: {h['text']}"
                                           for h in s.get("homework_list", [])]}),
    SWSensor(key="latest_change", icon="mdi:bell-ring",
             value=lambda s: (s.get("latest_change") or {}).get("message", "keine")[:250],
             attrs=lambda s: dict(s["latest_change"]) if s.get("latest_change") else {}),
    SWSensor(key="changes_24h", icon="mdi:history", state_class="measurement", value=lambda s: s["changes_24h"]),
    SWSensor(key="last_check", device_class=SensorDeviceClass.TIMESTAMP, value=lambda s: _ts(s.get("last_check"))),
)


async def async_setup_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(StundenwaechterSensor(entry.runtime_data, d) for d in SENSORS)


class StundenwaechterSensor(StundenwaechterEntity, SensorEntity):
    entity_description: SWSensor

    def __init__(self, coordinator, description: SWSensor) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.state_data)

    @property
    def extra_state_attributes(self) -> dict | None:
        f = self.entity_description.attrs
        return f(self.state_data) if f else None
