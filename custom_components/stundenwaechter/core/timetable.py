# Automatisch kopiert aus dem Stundenwächter-Hauptprojekt (tools/sync_ha_core.py) – hier nicht ändern.
"""Stundenplan abrufen und in ein schlankes eigenes Format normalisieren.

Endpoint (verifiziert): GET /WebUntis/api/rest/view/v1/timetable/entries
  ?start=YYYY-MM-DD&end=YYYY-MM-DD&format=4&resourceType=STUDENT&resources=<person_id>
  &periodTypes=&timetableType=MY_TIMETABLE&layout=START_TIME
Antwort: days[] -> gridEntries[] mit
  duration.start/end, status (REGULAR | CHANGED | CANCELLED | ...), type (NORMAL_TEACHING_PERIOD | EXAM ...),
  position1..7[] je {current, removed} mit type SUBJECT/TEACHER/ROOM/CLASS,
  substitutionText, lessonInfo, texts[] {type, text}.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from .auth import UntisAuth, jwt_claims

log = logging.getLogger(__name__)

ENTRIES_PATH = "/WebUntis/api/rest/view/v1/timetable/entries"
# Antwort: data.homeworks[] {id, lessonId, date, dueDate (YYYYMMDD), text, remark, completed},
#          data.lessons[] {id, subject}
HOMEWORK_PATH = "/WebUntis/api/homeworks/lessons"


@dataclass
class Lesson:
    key: str
    date: str          # YYYY-MM-DD
    start: str         # HH:MM
    end: str           # HH:MM
    subject: str
    subject_long: str
    teachers: list[str] = field(default_factory=list)
    rooms: list[str] = field(default_factory=list)
    removed_teachers: list[str] = field(default_factory=list)
    removed_rooms: list[str] = field(default_factory=list)
    status: str = "REGULAR"   # REGULAR | CHANGED | CANCELLED | ...
    kind: str = ""            # NORMAL_TEACHING_PERIOD | EXAM | ...
    text: str = ""            # Vertretungstext / Info
    notes: str = ""           # Stundennotiz / Lehrstoff-Info (lessonText, notesAll)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Homework:
    id: int
    subject: str       # Kurzname, passend zu Lesson.subject
    date: str          # aufgegeben am (YYYY-MM-DD)
    due: str           # fällig am (YYYY-MM-DD)
    text: str
    remark: str = ""
    completed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _iso(d: int | str) -> str:
    s = str(d)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def normalize_homeworks(raw: dict) -> list[Homework]:
    data = raw.get("data") or raw
    subj = {l["id"]: l.get("subject") or "" for l in data.get("lessons") or []}
    out = []
    for h in data.get("homeworks") or []:
        if not (h.get("text") or "").strip():
            continue
        out.append(Homework(
            id=h["id"], subject=subj.get(h.get("lessonId"), ""),
            date=_iso(h["date"]), due=_iso(h["dueDate"]),
            text=h["text"].strip(), remark=(h.get("remark") or "").strip(),
            completed=bool(h.get("completed"))))
    out.sort(key=lambda h: (h.due, h.subject))
    return out


def _names(positions, typ: str, which: str) -> list[str]:
    out = []
    for p in positions or []:
        obj = (p or {}).get(which)
        if obj and obj.get("type") == typ:
            out.append(obj.get("shortName") or obj.get("displayName") or "?")
    return out


# Vertretungstexte, die faktisch einen Ausfall bedeuten (WebUntis meldet sie als CHANGED).
CANCEL_TEXTS = ("studierzeit",)


def _status(e: dict, texts: list[str]) -> str:
    status = e.get("status") or "REGULAR"
    if status != "CANCELLED" and any(m in t.lower() for t in texts for m in CANCEL_TEXTS):
        return "CANCELLED"
    return status


def normalize(raw: dict) -> dict[str, Lesson]:
    lessons: dict[str, Lesson] = {}
    for day in raw.get("days", []):
        for e in day.get("gridEntries", []):
            pos = []
            for i in range(1, 8):
                pos.extend(e.get(f"position{i}") or [])
            start = e["duration"]["start"]   # 2026-12-07T07:45
            end = e["duration"]["end"]
            d, t0 = start.split("T")
            subj = _names(pos, "SUBJECT", "current") or _names(pos, "SUBJECT", "removed")
            subj_long = next((((p or {}).get("current") or (p or {}).get("removed") or {}).get("longName", "")
                              for p in pos
                              if (((p or {}).get("current") or (p or {}).get("removed") or {}).get("type") == "SUBJECT")),
                             "")
            texts = [x.get("text", "") for x in e.get("texts") or [] if x.get("text")]
            for extra in (e.get("substitutionText"), e.get("lessonInfo")):
                if extra and extra not in texts:
                    texts.append(extra)
            ids = "-".join(str(i) for i in e.get("ids") or [])
            key = f"{d}|{t0}|{ids or (subj[0] if subj else '?')}"
            lessons[key] = Lesson(
                key=key, date=d, start=t0, end=end.split("T")[1],
                subject=subj[0] if subj else (e.get("name") or "?"),
                subject_long=subj_long,
                teachers=_names(pos, "TEACHER", "current"),
                rooms=_names(pos, "ROOM", "current"),
                removed_teachers=_names(pos, "TEACHER", "removed"),
                removed_rooms=_names(pos, "ROOM", "removed"),
                status=_status(e, texts),
                kind=e.get("type") or "",
                text=" | ".join(texts),
                notes="\n".join(dict.fromkeys(
                    x.strip() for x in (e.get("lessonText"), e.get("notesAll")) if x and x.strip())),
            )
    return lessons


class TimetableClient:
    def __init__(self, auth: UntisAuth):
        self.auth = auth

    def _get(self, path: str, params: dict) -> dict:
        for attempt in (1, 2):
            tok = self.auth.token(force=attempt == 2)
            r = self.auth.s.get(self.auth.untis + path, params=params, timeout=30,
                                headers={"Authorization": f"Bearer {tok}",
                                         "Accept": "application/json"})
            if r.status_code in (401, 403) and attempt == 1:
                log.info("API %s -> %s, Token/Session erneuern", path, r.status_code)
                self.auth.invalidate()
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("unreachable")

    def fetch(self, start: date, end: date) -> dict[str, Lesson]:
        person_id = jwt_claims(self.auth.token())["person_id"]
        raw = self._get(ENTRIES_PATH, {
            "start": start.isoformat(), "end": end.isoformat(), "format": 4,
            "resourceType": "STUDENT", "resources": person_id, "periodTypes": "",
            "timetableType": "MY_TIMETABLE", "layout": "START_TIME",
        })
        if raw.get("errors"):
            log.warning("API meldet Fehler: %s", raw["errors"])
        lessons = normalize(raw)
        log.info("Stundenplan %s..%s: %d Stunden", start, end, len(lessons))
        return lessons

    def homeworks(self, start: date, end: date) -> list[Homework]:
        """Hausaufgaben (aufgegeben oder fällig) im Zeitraum. Fehler -> leere Liste."""
        try:
            raw = self._get(HOMEWORK_PATH, {"startDate": f"{start:%Y%m%d}", "endDate": f"{end:%Y%m%d}"})
            hw = normalize_homeworks(raw)
            log.info("Hausaufgaben %s..%s: %d", start, end, len(hw))
            return hw
        except Exception as e:  # Hausaufgaben sind Zusatz, dürfen den Plan nie blockieren
            log.warning("Hausaufgaben nicht abrufbar: %s", e)
            return []


def window(weeks: int, today: date | None = None) -> tuple[date, date]:
    """Heute bis Ende der Woche (weeks-1) Wochen später (Freitag/Sonntag)."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    return today, monday + timedelta(weeks=weeks - 1, days=6)
