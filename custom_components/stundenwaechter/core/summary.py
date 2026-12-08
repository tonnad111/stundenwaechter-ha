# Automatisch kopiert aus dem Stundenwächter-Hauptprojekt (tools/sync_ha_core.py) – hier nicht ändern.
"""Kompakte Zusammenfassung des Stundenplans (Sensorwerte) und Änderungstexte.

Genutzt vom Server (/api/ha/v1/state) und von der Home-Assistant-Integration.
Nur Standardbibliothek.
"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
KIND_TEXT = {"NEU": "Neue Stunde", "ENTFALL": "Entfall", "RAUM": "Raumwechsel", "LEHRER": "Lehrerwechsel",
             "STATUS": "Statusänderung", "TEXT": "Info", "WEG": "Stunde entfernt"}


_SEK = re.compile(r"\s*Sek\.?\s*(I{1,2}|\d)\s*$", re.I)


def _cancelled(l: dict) -> bool:
    return l["status"] == "CANCELLED" or "studierzeit" in (l.get("text") or "").lower()


def _lesson(l: dict) -> dict:
    return {
        "date": l["date"], "start": l["start"], "end": l["end"],
        "subject": l["subject"], "title": _SEK.sub("", l.get("subject_long") or "") or l["subject"],
        "rooms": l["rooms"], "teachers": l["teachers"],
        "cancelled": _cancelled(l), "changed": l["status"] == "CHANGED" and not _cancelled(l),
        "exam": l.get("kind") == "EXAM", "text": l.get("text") or "", "notes": l.get("notes") or "",
    }


def _day(lessons: list[dict], d: str) -> dict:
    items = [_lesson(l) for l in lessons if l["date"] == d]
    held = [x for x in items if not x["cancelled"]]
    wd = WEEKDAYS[datetime.fromisoformat(d).weekday()]
    return {
        "date": d, "weekday": wd, "lessons": len(items), "cancelled": len(items) - len(held),
        "start": held[0]["start"] if held else None, "end": max((x["end"] for x in held), default=None),
        "items": items,
    }


def change_line(c: dict) -> str:
    d = datetime.fromisoformat(c["date"])
    return f"{WEEKDAYS[d.weekday()][:2]} {d:%d.%m.} {c['start']} {c['subject']}: " \
           f"{c['detail'].replace(' -> ', ' → ')}"


def change_out(c: dict) -> dict:
    return {**c, "kind_text": KIND_TEXT.get(c["kind"], c["kind"]), "message": change_line(c),
            "cancellation": c["kind"] == "ENTFALL"}


def summary(snap: dict | None, user, school_name: str, recent_changes: list[dict]) -> dict:
    now = datetime.now(TZ)
    today = now.date().isoformat()
    lessons = sorted((snap or {}).get("lessons", {}).values(), key=lambda l: (l["date"], l["start"]))
    homeworks = (snap or {}).get("homeworks", [])
    days = sorted({l["date"] for l in lessons})
    next_day = next((d for d in days if d > today), None)
    hm = now.strftime("%H:%M")
    upcoming = [l for l in lessons if (l["date"], l["end"]) >= (today, hm)]
    nxt = next((l for l in upcoming if not _cancelled(l)), None)
    cancelled_up = [_lesson(l) for l in upcoming if _cancelled(l)]
    open_hw = [h for h in homeworks if h["due"] >= today and not h.get("completed")]
    t, n = _day(lessons, today), _day(lessons, next_day) if next_day else None
    last = recent_changes[-1] if recent_changes else None
    day_ago = now.timestamp() - 86400
    return {
        # flache Werte für einfache Sensoren
        "status": user["status"],
        "school": school_name,
        "last_check": datetime.fromtimestamp(user["last_check"], TZ).isoformat() if user["last_check"] else None,
        "cancelled_today": t["cancelled"],
        "cancelled_next_day": n["cancelled"] if n else 0,
        "cancelled_upcoming": len(cancelled_up),
        "school_start_today": t["start"],
        "school_end_today": t["end"],
        "next_day": n["date"] if n else None,
        "school_start_next_day": n["start"] if n else None,
        "next_lesson": _lesson(nxt) if nxt else None,
        "homework_open": len(open_hw),
        "changes_24h": sum(1 for c in recent_changes if c["created"] >= day_ago),
        "latest_change": change_out(last) if last else None,
        # Details
        "today": t,
        "next": n,
        "cancelled_list": cancelled_up,
        "homework_list": open_hw,
    }
