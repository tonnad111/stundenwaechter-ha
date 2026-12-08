"""Schlanker Client für die Home-Automation-API des Stundenwächter-Servers.

Endpunkte (Header 'Authorization: Bearer sw_…', nur Lesen):
  GET /api/ha/v1/state      Zusammenfassung (flache Werte + Details)
  GET /api/ha/v1/timetable  Stundenplan + Hausaufgaben
  GET /api/ha/v1/changes    Änderungen (?after=<id>)
"""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp


class StundenwaechterError(Exception):
    """Server nicht erreichbar oder unerwartete Antwort."""


class AuthError(StundenwaechterError):
    """Schlüssel ungültig oder gelöscht."""


class StundenwaechterApi:
    def __init__(self, session: aiohttp.ClientSession, url: str, key: str) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._key = key.strip()

    async def _get(self, path: str, params: dict | None = None) -> Any:
        try:
            async with asyncio.timeout(20):
                resp = await self._session.get(
                    f"{self._url}{path}", params=params,
                    headers={"Authorization": f"Bearer {self._key}", "Accept": "application/json"})
                if resp.status == 401:
                    raise AuthError("Schlüssel ungültig")
                if resp.status != 200:
                    raise StundenwaechterError(f"HTTP {resp.status}")
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise StundenwaechterError(str(err) or type(err).__name__) from err

    async def state(self) -> dict:
        return await self._get("/api/ha/v1/state")

    async def timetable(self) -> dict:
        return await self._get("/api/ha/v1/timetable")

    async def changes(self, after: int) -> list[dict]:
        data = await self._get("/api/ha/v1/changes", {"after": after})
        return data.get("changes", [])
