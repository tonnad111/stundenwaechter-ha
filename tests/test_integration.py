"""Lädt die Integration in einem echten Home Assistant (pytest-homeassistant-custom-component)."""
from datetime import timedelta

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.stundenwaechter.const import DOMAIN

URL = "https://sw.example"
KEY = "sw_testkey"

STATE = {
    "status": "ok", "school": "Gymnasium Lehrte", "last_check": "2026-12-08T13:55:00+01:00",
    "cancelled_today": 2, "cancelled_next_day": 1, "cancelled_upcoming": 3,
    "school_start_today": "07:45", "school_end_today": "13:10", "next_day": "2026-12-09",
    "school_start_next_day": "07:45",
    "next_lesson": {"date": "2026-12-09", "start": "07:45", "end": "09:20", "subject": "WN.",
                    "title": "Werte und Normen", "rooms": ["CT01"], "teachers": ["RSA"],
                    "cancelled": False, "changed": False, "exam": False, "text": "", "notes": ""},
    "homework_open": 1, "changes_24h": 1,
    "latest_change": {"id": 5, "kind": "ENTFALL", "message": "Mi 09.12. 11:35 KU.: Stunde entfällt"},
    "today": {"items": [{"start": "09:40", "title": "Biologie", "cancelled": True}]},
    "next": {"items": []}, "cancelled_list": [], "homework_list": [
        {"due": "2026-12-09", "subject": "WN.", "text": "AB S. 1-2"}],
}
TT = {"lessons": [
    {"date": "2026-12-09", "start": "07:45", "end": "09:20", "subject": "WN.", "subject_long": "Werte und Normen Sek.2",
     "teachers": ["RSA"], "rooms": ["CT01"], "removed_teachers": [], "status": "REGULAR", "kind": "", "text": ""},
    {"date": "2026-12-09", "start": "11:35", "end": "12:20", "subject": "KU.", "subject_long": "Kunst",
     "teachers": ["KAC"], "rooms": ["272"], "removed_teachers": [], "status": "CHANGED", "kind": "",
     "text": "Studierzeit"},
], "homeworks": []}
CHANGES_OLD = {"changes": [{"id": 5, "kind": "ENTFALL", "cancellation": True, "date": "2026-12-09",
                            "start": "11:35", "subject": "KU.", "detail": "Stunde entfällt",
                            "message": "Mi 09.12. 11:35 KU.: Stunde entfällt", "kind_text": "Entfall"}]}


def mock_api(aioclient_mock, changes=CHANGES_OLD, status=200):
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/api/ha/v1/state", json=STATE, status=status)
    aioclient_mock.get(f"{URL}/api/ha/v1/timetable", json=TT, status=status)
    aioclient_mock.get(f"{URL}/api/ha/v1/changes", json=changes, status=status)


async def test_config_flow(hass: HomeAssistant, aioclient_mock):
    mock_api(aioclient_mock)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"

    r2 = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": URL, "api_key": "falsch"})
    assert r2["errors"] == {"api_key": "invalid_key_format"}

    r3 = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": URL + "/", "api_key": KEY})
    assert r3["type"] is FlowResultType.CREATE_ENTRY
    assert r3["title"] == "Gymnasium Lehrte"
    assert r3["data"] == {"url": URL, "api_key": KEY}
    await hass.async_block_till_done()


async def test_config_flow_bad_key(hass: HomeAssistant, aioclient_mock):
    mock_api(aioclient_mock, status=401)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r2 = await hass.config_entries.flow.async_configure(r["flow_id"], {"url": URL, "api_key": KEY})
    assert r2["errors"] == {"api_key": "invalid_auth"}


async def _setup(hass, aioclient_mock, options=None):
    mock_api(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, title="Gymnasium Lehrte", unique_id="abc",
                            data={"url": URL, "api_key": KEY},
                            options=options or {"persistent_notification": True, "only_cancellations": False,
                                                "notify_services": [], "scan_interval_minutes": 5})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _eid(hass, platform, key):
    """Entity-ID über die unique_id finden (unabhängig von Sprache/Namen)."""
    from homeassistant.helpers import entity_registry as er
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"abc_{key}")


async def test_entities(hass: HomeAssistant, aioclient_mock):
    await _setup(hass, aioclient_mock)
    st = lambda p, k: hass.states.get(_eid(hass, p, k))
    assert st("sensor", "cancelled_today").state == "2"
    assert st("sensor", "cancelled_today").attributes["stunden"] == ["09:40 Biologie"]
    assert st("binary_sensor", "cancellation_today").state == "on"
    assert st("sensor", "school_end_today").state == "13:10"
    nxt = st("sensor", "next_lesson")
    assert nxt.state == "07:45 Werte und Normen (CT01)" and nxt.attributes["rooms"] == ["CT01"]
    hw = st("sensor", "homework_open")
    assert hw.state == "1" and hw.attributes["aufgaben"] == ["2026-12-09 WN.: AB S. 1-2"]
    assert st("binary_sensor", "login_problem").state == "off"
    assert st("sensor", "last_check").state.startswith("2026-12-08T12:55")
    cal_id = _eid(hass, "calendar", "timetable")
    events = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": cal_id, "start_date_time": "2026-12-09 00:00:00", "end_date_time": "2026-12-10 00:00:00"},
        blocking=True, return_response=True)
    ev = events[cal_id]["events"]
    assert [e["summary"] for e in ev] == ["Werte und Normen", "Entfällt: Kunst"]
    assert ev[0]["location"] == "CT01"


async def test_new_change_fires_event_and_notification(hass: HomeAssistant, aioclient_mock):
    await _setup(hass, aioclient_mock)
    fired = []
    hass.bus.async_listen("stundenwaechter_change", lambda e: fired.append(e.data))
    # Erster Lauf hat bestehende Änderungen nur gemerkt, nicht gemeldet
    assert fired == []
    assert not hass.states.async_entity_ids("persistent_notification")

    new = {"changes": [{"id": 6, "kind": "RAUM", "cancellation": False, "date": "2026-12-10", "start": "07:45",
                        "subject": "SP.", "detail": "HS1 -> HS2", "message": "Do 10.12. 07:45 SP.: HS1 → HS2",
                        "kind_text": "Raumwechsel"}]}
    mock_api(aioclient_mock, changes=new)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()

    assert len(fired) == 1 and fired[0]["kind"] == "RAUM" and fired[0]["school"] == "Gymnasium Lehrte"
    # after=5 wurde abgefragt
    assert any("after=5" in str(c[1]) for c in aioclient_mock.mock_calls)
    from homeassistant.components import persistent_notification
    notes = persistent_notification._async_get_or_create_notifications(hass)
    assert any("HS1 → HS2" in n["message"] for n in notes.values())


async def test_only_cancellations_filter(hass: HomeAssistant, aioclient_mock):
    await _setup(hass, aioclient_mock, {"persistent_notification": True, "only_cancellations": True,
                                         "notify_services": [], "scan_interval_minutes": 5})
    new = {"changes": [{"id": 7, "kind": "RAUM", "cancellation": False, "date": "2026-12-10", "start": "07:45",
                        "subject": "SP.", "detail": "x", "message": "Raum", "kind_text": "Raumwechsel"}]}
    mock_api(aioclient_mock, changes=new)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    from homeassistant.components import persistent_notification
    assert not persistent_notification._async_get_or_create_notifications(hass)


async def test_auth_failure_starts_reauth(hass: HomeAssistant, aioclient_mock):
    entry = await _setup(hass, aioclient_mock)
    mock_api(aioclient_mock, status=401)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)
