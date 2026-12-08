# Automatisch kopiert aus dem Stundenwächter-Hauptprojekt (tools/sync_ha_core.py) – hier nicht ändern.
"""Vergleich zweier Stundenplan-Stände + Speicherung als JSON."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .timetable import Lesson

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


@dataclass
class Change:
    kind: str      # NEU | ENTFALL | RAUM | LEHRER | STATUS | TEXT | WEG
    lesson: dict
    detail: str

    def line(self) -> str:
        d = date.fromisoformat(self.lesson["date"])
        when = f"{WEEKDAYS[d.weekday()]} {d:%d.%m.} {self.lesson['start']}"
        return f"[{self.kind}] {when} {self.lesson['subject']}: {self.detail}"


def load_state(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, start: date, end: date, lessons: dict[str, Lesson]) -> None:
    data = {"start": start.isoformat(), "end": end.isoformat(),
            "lessons": {k: v.to_dict() for k, v in lessons.items()}}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _fmt(xs: list[str]) -> str:
    return ", ".join(xs) or "–"


def _is_cancelled(l: dict) -> bool:
    return l["status"] == "CANCELLED"


def diff(old_state: dict, new: dict[str, Lesson], start: date, end: date) -> list[Change]:
    """Nur Tage vergleichen, die in beiden Ständen abgedeckt und nicht vergangen sind."""
    ov_start = max(start.isoformat(), old_state["start"], date.today().isoformat())
    ov_end = min(end.isoformat(), old_state["end"])

    def in_range(l: dict) -> bool:
        return ov_start <= l["date"] <= ov_end

    old = {k: v for k, v in old_state["lessons"].items() if in_range(v)}
    cur = {k: v.to_dict() for k, v in new.items() if in_range(v.to_dict())}
    changes: list[Change] = []

    for k, n in cur.items():
        o = old.get(k)
        if o is None:
            changes.append(Change("NEU", n, f"{n['start']}-{n['end']} Raum {_fmt(n['rooms'])}, "
                                            f"{_fmt(n['teachers'])}" + (f" ({n['text']})" if n['text'] else "")))
            continue
        if _is_cancelled(n) and not _is_cancelled(o):
            changes.append(Change("ENTFALL", n, "Stunde entfällt" + (f" ({n['text']})" if n['text'] else "")))
            continue
        if not _is_cancelled(n) and _is_cancelled(o):
            changes.append(Change("STATUS", n, "findet doch statt"))
        if n["rooms"] != o["rooms"]:
            changes.append(Change("RAUM", n, f"{_fmt(o['rooms'])} -> {_fmt(n['rooms'])}"))
        if n["teachers"] != o["teachers"]:
            changes.append(Change("LEHRER", n, f"{_fmt(o['teachers'])} -> {_fmt(n['teachers'])}"
                                               + (" (Vertretung)" if n["status"] == "CHANGED" else "")))
        if n["status"] != o["status"] and not (_is_cancelled(n) or _is_cancelled(o)):
            changes.append(Change("STATUS", n, f"{o['status']} -> {n['status']}"))
        if n["text"] != o["text"] and n["text"]:
            changes.append(Change("TEXT", n, n["text"]))

    for k, o in old.items():
        if k not in cur:
            changes.append(Change("WEG", o, "Stunde nicht mehr im Plan (evtl. verschoben)"))

    changes.sort(key=lambda c: (c.lesson["date"], c.lesson["start"]))
    return changes
