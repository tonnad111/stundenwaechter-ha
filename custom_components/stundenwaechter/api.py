"""Direkter Zugriff auf IServ + WebUntis (ohne Stundenwächter-Server).

Der Login-Code (core/) arbeitet blockierend mit requests und läuft deshalb im Executor.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from .core.auth import FlowError, LoginError, UnsupportedLoginError, UntisAuth
from .core.timetable import Homework, Lesson, TimetableClient, window

SCHOOLS_FILE = Path(__file__).parent / "core" / "schools.json"


class StundenwaechterError(Exception):
    """IServ/WebUntis nicht erreichbar oder unerwartete Antwort."""


class AuthError(StundenwaechterError):
    """IServ hat Benutzername/Passwort abgelehnt."""

    def __init__(self, msg: str, wait_seconds: int | None = None) -> None:
        super().__init__(msg)
        self.wait_seconds = wait_seconds


class UnsupportedError(StundenwaechterError):
    """Schule nutzt 2FA oder eine unbekannte Zustimmungsseite."""


@dataclass(frozen=True)
class School:
    id: str
    name: str
    plz: str
    city: str
    street: str
    untis: str
    iserv: str

    @property
    def label(self) -> str:
        place = f"{self.plz} {self.city}".strip() or self.street
        return f"{self.name} – {place}" if place else self.name


@lru_cache(maxsize=1)
def load_schools() -> dict[str, School]:
    """Schulkatalog (blockierendes Lesen, daher im Executor aufrufen)."""
    raw = json.loads(SCHOOLS_FILE.read_text(encoding="utf-8"))
    return {s["id"]: School(**s) for s in raw}


class DirectClient:
    """Hält die IServ/WebUntis-Sitzung eines Zugangs. Alle Methoden blockieren."""

    def __init__(self, school: School, username: str, password: str) -> None:
        self.school = school
        self._auth = UntisAuth(school.iserv, school.untis, username, password, school=school.id)
        self._tt = TimetableClient(self._auth)

    def login(self) -> None:
        """Prüft die Zugangsdaten (IServ-Login + WebUntis-Token)."""
        self._call(lambda: (self._auth.iserv_login(), self._auth.token()))

    def fetch(self, weeks: int) -> tuple[date, date, dict[str, Lesson], list[Homework]]:
        start, end = window(weeks)

        def run():
            lessons = self._tt.fetch(start, end)
            # auch ältere Aufgaben, die erst im Fenster fällig werden
            homeworks = self._tt.homeworks(start - timedelta(days=21), end)
            return lessons, homeworks

        lessons, homeworks = self._call(run)
        return start, end, lessons, homeworks

    @staticmethod
    def _call(fn):
        try:
            return fn()
        except UnsupportedLoginError as err:
            raise UnsupportedError(str(err)) from err
        except LoginError as err:
            raise AuthError(str(err), err.wait_seconds) from err
        except (FlowError, OSError, ValueError, KeyError) as err:
            raise StundenwaechterError(str(err) or type(err).__name__) from err
