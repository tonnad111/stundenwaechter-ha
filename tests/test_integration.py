"""Lädt die Integration in einem echten Home Assistant (pytest-homeassistant-custom-component).

IServ/WebUntis werden durch FakeClient ersetzt; Uhrzeit fest auf Di 08.12.2026 10:00 (Berlin).
"""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stundenwaechter.api import AuthError, School, StundenwaechterError, UnsupportedError
from custom_components.stundenwaechter.const import DOMAIN
from custom_components.stundenwaechter.core.timetable import Homework, Lesson

NOW = "2026-12-08 09:00:00+00:00"
SCHOOL = School(id="gym-lehrte", name="Gymnasium Lehrte", plz="31275", city="Lehrte", street="",
                untis="https://gym-lehrte.webuntis.com", iserv="https://gym-lehrte.de")
SCHOOLS = {SCHOOL.id: SCHOOL}
DATA = {"school": SCHOOL.id, "username": "max.muster", "password": "geheim"}
OPTIONS = {"persistent_notification": True, "only_cancellations": False, "notify_services": [],
           "scan_interval_minutes": 10, "weeks": 2}


def L(key, d, start, end, subject, long, rooms, status="REGULAR", text="", teachers=("RSA",)):
    return Lesson(key=key, date=d, start=start, end=end, subject=subject, subject_long=long,
                  teachers=list(teachers), rooms=list(rooms), status=status, text=text)


def base_lessons() -> dict[str, Lesson]:
    ls = [
        L("1", "2026-12-08", "07:45", "09:20", "MA.", "Mathematik", ["101"]),
        L("2", "2026-12-08", "09:40", "11:15", "BI.", "Biologie", ["B1"], status="CANCELLED"),
        L("3", "2026-12-08", "11:35", "13:10", "DE.", "Deutsch", ["204"]),
        L("4", "2026-12-09", "07:45", "09:20", "WN.", "Werte und Normen Sek.2", ["CT01"]),
        L("5", "2026-12-09", "11:35", "12:20", "KU.", "Kunst", ["272"], status="CHANGED", text="Studierzeit"),
        L("6", "2026-12-10", "07:45", "09:20", "SP.", "Sport", ["HS1"]),
    ]
    return {l.key: l for l in ls}


HOMEWORK = [Homework(id=1, subject="WN.", date="2026-12-01", due="2026-12-09", text="AB S. 1-2")]


class FakeClient:
    """Ersetzt DirectClient; Verhalten über Klassenattribute steuerbar."""
    login_error: Exception | None = None
    fetch_error: Exception | None = None
    lessons: dict[str, Lesson] = {}
    logins: list[tuple[str, str]] = []

    def __init__(self, school, username, password):
        self.school, self.username, self.password = school, username, password

    def login(self):
        FakeClient.logins.append((self.username, self.password))
        if FakeClient.login_error:
            raise FakeClient.login_error

    def fetch(self, weeks):
        if FakeClient.fetch_error:
            raise FakeClient.fetch_error
        return date(2026, 12, 7), date(2026, 12, 20), dict(FakeClient.lessons), list(HOMEWORK)


@pytest.fixture(autouse=True)
def fake(freezer):
    freezer.move_to(NOW)
    FakeClient.login_error = None
    FakeClient.fetch_error = None
    FakeClient.lessons = base_lessons()
    FakeClient.logins = []
    with patch("custom_components.stundenwaechter.config_flow.DirectClient", FakeClient), \
         patch("custom_components.stundenwaechter.coordinator.DirectClient", FakeClient), \
         patch("custom_components.stundenwaechter.config_flow.load_schools", return_value=SCHOOLS), \
         patch("custom_components.stundenwaechter.coordinator.load_schools", return_value=SCHOOLS):
        yield FakeClient


async def _tick(hass, freezer, minutes=11):
    """Zeit vorstellen und eine Abfrage auslösen (wie der Intervall-Timer)."""
    freezer.tick(timedelta(minutes=minutes))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def _setup(hass, options=None) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, version=2, title=SCHOOL.name, unique_id="gym-lehrte:max.muster",
                            data=DATA, options=options or OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _eid(hass, platform, key, entry):
    from homeassistant.helpers import entity_registry as er
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.unique_id}_{key}") \
        or er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")


# --- Einrichtung -----------------------------------------------------------------------------

async def _start_flow(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    return r["flow_id"]


async def test_config_flow_creates_entry(hass: HomeAssistant):
    flow = await _start_flow(hass)
    r = await hass.config_entries.flow.async_configure(
        flow, {"school": SCHOOL.id, "username": " Max.Muster ", "password": "geheim"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["title"] == "Gymnasium Lehrte"
    assert r["data"] == DATA
    assert r["result"].unique_id == "gym-lehrte:max.muster"
    assert FakeClient.logins == [("max.muster", "geheim")]
    await hass.async_block_till_done()


@pytest.mark.parametrize(("error", "key"), [
    (AuthError("falsch"), "invalid_auth"),
    (UnsupportedError("Schule nutzt Zwei-Faktor-Anmeldung (2FA) – wird nicht unterstützt"), "two_factor"),
    (UnsupportedError("abweichende Zustimmungsseite"), "unsupported_consent"),
    (StundenwaechterError("timeout"), "cannot_connect"),
])
async def test_config_flow_errors(hass: HomeAssistant, error, key):
    FakeClient.login_error = error
    flow = await _start_flow(hass)
    r = await hass.config_entries.flow.async_configure(
        flow, {"school": SCHOOL.id, "username": "max.muster", "password": "x"})
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": key}

    FakeClient.login_error = None   # danach klappt es im selben Formular
    r = await hass.config_entries.flow.async_configure(
        flow, {"school": SCHOOL.id, "username": "max.muster", "password": "geheim"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_config_flow_lockout_hint(hass: HomeAssistant):
    FakeClient.login_error = AuthError("gesperrt", wait_seconds=60)
    flow = await _start_flow(hass)
    r = await hass.config_entries.flow.async_configure(
        flow, {"school": SCHOOL.id, "username": "max.muster", "password": "x"})
    assert r["errors"] == {"base": "invalid_auth"}
    assert "60 s" in r["description_placeholders"]["detail"]


async def test_config_flow_duplicate(hass: HomeAssistant):
    await _setup(hass)
    flow = await _start_flow(hass)
    r = await hass.config_entries.flow.async_configure(
        flow, {"school": SCHOOL.id, "username": "MAX.MUSTER", "password": "geheim"})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "already_configured"


async def test_options_flow(hass: HomeAssistant):
    entry = await _setup(hass)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] is FlowResultType.FORM
    r = await hass.config_entries.options.async_configure(r["flow_id"], {
        "notify_services": [], "persistent_notification": False, "only_cancellations": True,
        "scan_interval_minutes": 15.0, "weeks": 3.0})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["scan_interval_minutes"] == 15 and entry.options["weeks"] == 3
    assert entry.state is ConfigEntryState.LOADED


# --- Entitäten -------------------------------------------------------------------------------

async def test_entities(hass: HomeAssistant):
    entry = await _setup(hass)
    st = lambda p, k: hass.states.get(_eid(hass, p, k, entry))
    assert st("sensor", "cancelled_today").state == "1"
    assert st("sensor", "cancelled_today").attributes["stunden"] == ["09:40 Biologie"]
    assert st("binary_sensor", "cancellation_today").state == "on"
    assert st("sensor", "cancelled_next_day").state == "1"      # Studierzeit zählt als Entfall
    assert st("sensor", "school_start_today").state == "07:45"
    assert st("sensor", "school_end_today").state == "13:10"
    nxt = st("sensor", "next_lesson")                            # 10:00 → Mathe vorbei, Bio fällt aus
    assert nxt.state == "11:35 Deutsch (204)" and nxt.attributes["rooms"] == ["204"]
    hw = st("sensor", "homework_open")
    assert hw.state == "1" and hw.attributes["aufgaben"] == ["2026-12-09 WN.: AB S. 1-2"]
    assert st("binary_sensor", "login_problem").state == "off"
    assert st("sensor", "last_check").state.startswith("2026-12-08T09:00")
    assert st("sensor", "changes_24h").state == "0"

    cal_id = _eid(hass, "calendar", "timetable", entry)
    events = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": cal_id, "start_date_time": "2026-12-09 00:00:00", "end_date_time": "2026-12-10 00:00:00"},
        blocking=True, return_response=True)
    ev = events[cal_id]["events"]
    assert [e["summary"] for e in ev] == ["Werte und Normen", "Entfällt: Kunst"]
    assert ev[0]["location"] == "CT01"


async def test_tomorrow_and_seven_days(hass: HomeAssistant):
    entry = await _setup(hass)
    st = lambda p, k: hass.states.get(_eid(hass, p, k, entry))
    # morgen (Mi 09.12.): WN 07:45–09:20, Kunst fällt aus (Studierzeit)
    assert st("sensor", "school_start_tomorrow").state == "07:45"
    assert st("sensor", "school_end_tomorrow").state == "09:20"
    assert st("sensor", "school_end_tomorrow").attributes["datum"] == "2026-12-09"
    assert st("sensor", "cancellation_today_text").state == "Ja"
    assert st("sensor", "cancellation_tomorrow_text").state == "Ja"
    assert st("sensor", "cancellation_tomorrow_text").attributes["stunden"] == ["11:35 Kunst (Studierzeit)"]
    assert st("sensor", "cancellation_week_text").state == "Ja"
    assert st("binary_sensor", "cancellation_tomorrow").state == "on"
    assert st("binary_sensor", "cancellation_week").state == "on"

    today = st("sensor", "day_0")
    assert today.state == "07:45–13:10"
    assert today.attributes["wochentag"] == "Dienstag" and today.attributes["entfall"] == "Ja"
    assert today.attributes["stunden"] == ["07:45–09:20 Mathematik (101)", "09:40–11:15 Entfällt: Biologie",
                                           "11:35–13:10 Deutsch (204)"]
    assert st("sensor", "day_1").state == "07:45–09:20"
    day2 = st("sensor", "day_2")
    assert day2.state == "07:45–09:20" and day2.attributes["entfall"] == "Nein"
    for i in range(3, 7):
        d = st("sensor", f"day_{i}")
        assert d.state == "frei" and d.attributes["stunden"] == []
    assert st("sensor", "day_6").attributes["datum"] == "2026-12-14"


async def test_no_cancellation_says_nein(hass: HomeAssistant):
    lessons = base_lessons()
    lessons["2"].status = "REGULAR"
    lessons["5"].status, lessons["5"].text = "REGULAR", ""
    FakeClient.lessons = lessons
    entry = await _setup(hass)
    st = lambda p, k: hass.states.get(_eid(hass, p, k, entry))
    assert st("sensor", "cancellation_today_text").state == "Nein"
    assert st("sensor", "cancellation_tomorrow_text").state == "Nein"
    assert st("sensor", "cancellation_week_text").state == "Nein"
    assert st("binary_sensor", "cancellation_week").state == "off"
    assert st("sensor", "school_end_tomorrow").state == "12:20"


# --- Änderungen ------------------------------------------------------------------------------

async def test_first_run_reports_nothing_then_change_fires(hass: HomeAssistant, freezer):
    entry = await _setup(hass)
    fired = []
    hass.bus.async_listen("stundenwaechter_change", lambda e: fired.append(e.data))
    from homeassistant.components import persistent_notification
    assert not persistent_notification._async_get_or_create_notifications(hass)

    lessons = base_lessons()
    lessons["6"].rooms = ["HS2"]
    lessons["4"].status = "CANCELLED"
    FakeClient.lessons = lessons
    await _tick(hass, freezer)

    kinds = sorted(f["kind"] for f in fired)
    assert kinds == ["ENTFALL", "RAUM"]
    raum = next(f for f in fired if f["kind"] == "RAUM")
    assert raum["school"] == "Gymnasium Lehrte" and raum["message"] == "Do 10.12. 07:45 SP.: HS1 → HS2"
    assert raum["cancellation"] is False
    notes = persistent_notification._async_get_or_create_notifications(hass)
    assert any("HS1 → HS2" in n["message"] for n in notes.values())
    assert hass.states.get(_eid(hass, "sensor", "changes_24h", entry)).state == "2"
    assert "HS1 → HS2" in hass.states.get(_eid(hass, "sensor", "latest_change", entry)).state \
        or "entfällt" in hass.states.get(_eid(hass, "sensor", "latest_change", entry)).state

    # Unveränderter Plan: keine neuen Meldungen
    fired.clear()
    await _tick(hass, freezer)
    assert fired == []


async def test_state_survives_restart(hass: HomeAssistant, freezer):
    """Gespeicherter Stand (.storage) verhindert, dass nach Neustart alles neu gemeldet wird."""
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    lessons = base_lessons()
    lessons["6"].rooms = ["HS3"]
    FakeClient.lessons = lessons
    fired = []
    hass.bus.async_listen("stundenwaechter_change", lambda e: fired.append(e.data))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert [f["kind"] for f in fired] == ["RAUM"]


async def test_only_cancellations_filter(hass: HomeAssistant, freezer):
    await _setup(hass, {**OPTIONS, "only_cancellations": True})
    lessons = base_lessons()
    lessons["6"].rooms = ["HS2"]
    FakeClient.lessons = lessons
    await _tick(hass, freezer)
    from homeassistant.components import persistent_notification
    assert not persistent_notification._async_get_or_create_notifications(hass)


# --- Fehler ----------------------------------------------------------------------------------

async def test_auth_failure_starts_reauth(hass: HomeAssistant, freezer):
    entry = await _setup(hass)
    FakeClient.fetch_error = AuthError("abgelehnt")
    await _tick(hass, freezer)
    flows = [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]
    assert len(flows) == 1

    r = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"password": "neu"})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reauth_successful"
    assert entry.data["password"] == "neu"
    assert FakeClient.logins[-1] == ("max.muster", "neu")


async def test_two_factor_blocks_setup(hass: HomeAssistant):
    FakeClient.fetch_error = UnsupportedError("2FA")
    entry = MockConfigEntry(domain=DOMAIN, version=2, title=SCHOOL.name, unique_id="u", data=DATA, options=OPTIONS)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_unreachable_marks_unavailable(hass: HomeAssistant, freezer):
    entry = await _setup(hass)
    FakeClient.fetch_error = StundenwaechterError("timeout")
    await _tick(hass, freezer)
    assert hass.states.get(_eid(hass, "sensor", "cancelled_today", entry)).state == "unavailable"
    FakeClient.fetch_error = None
    await _tick(hass, freezer)
    assert hass.states.get(_eid(hass, "sensor", "cancelled_today", entry)).state == "1"


def test_interval_school_hours():
    from datetime import datetime
    from custom_components.stundenwaechter.coordinator import interval_for
    assert interval_for(datetime(2026, 12, 8, 10, 0), 10) == timedelta(minutes=10)   # Di 10 Uhr
    assert interval_for(datetime(2026, 12, 8, 18, 0), 10) == timedelta(minutes=30)   # abends
    assert interval_for(datetime(2026, 12, 12, 10, 0), 10) == timedelta(minutes=30)  # Samstag
    assert interval_for(datetime(2026, 12, 8, 10, 0), 45) == timedelta(minutes=45)


async def test_v1_entry_needs_new_setup(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN, version=1, title="Alt", unique_id="old",
                            data={"url": "https://sw.example", "api_key": "sw_x"})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"migrate_{entry.entry_id}")


async def test_remove_entry_deletes_store(hass: HomeAssistant, hass_storage):
    entry = await _setup(hass)
    key = f"{DOMAIN}.{entry.entry_id}"
    await hass.async_block_till_done()
    assert key in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


def test_school_catalog_loads():
    from custom_components.stundenwaechter.api import load_schools
    schools = load_schools()
    assert len(schools) > 400
    assert all(s.iserv.startswith("https://") and s.untis.startswith("https://") for s in schools.values())
