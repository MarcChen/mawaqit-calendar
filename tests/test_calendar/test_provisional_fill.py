import json
from datetime import date
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar

from src.calendar.provisional_fill import (
    build_provisional_january,
    fill_all_januaries,
    fill_january,
    target_year,
)
from src.calendar.refresh_planner import RefreshSafetyError

PARIS = ZoneInfo("Europe/Paris")
PRAYERS = {
    "fajr": "06:13",  # UTC, i.e. 07:13 in Paris
    "dhuhr": "11:59",
    "asr": "13:49",
    "maghrib": "16:11",
    "isha": "18:00",
}


def january_events(year=2026):
    return [
        {
            "iCalUID": f"mosque-{year}01{day:02}-{prayer}@mawaqit-calendar",
            "start": {"dateTime": f"{year}-01-{day:02}T{time}:00Z"},
            "end": {"dateTime": f"{year}-01-{day:02}T{time}:30Z"},
            "description": "Prayer time at Mosque",
        }
        for day in range(1, 32)
        for prayer, time in PRAYERS.items()
    ]


class FakeClient:
    def __init__(self, events):
        self.events = events
        self.imported = []

    def list_events(self, calendar_id, time_min, time_max):
        return [
            event
            for event in self.events
            if time_min <= event["start"]["dateTime"] < time_max
        ]

    def add_events_from_ics_batch(self, calendar_id, ics_path):
        with open(ics_path, encoding="utf-8") as file:
            events = Calendar.from_ical(file.read()).walk("VEVENT")
        self.imported.extend(str(event["uid"]) for event in events)


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "registry.json"
    url = (
        "https://calendar.google.com/calendar/ical/"
        "id%40group.calendar.google.com/public/basic.ics"
    )
    entry = {
        "url": "https://mawaqit.net/fr/mosque",
        "calendarUrl": url,
        "timezone": "Europe/Paris",
    }
    path.write_text(json.dumps({"mosque": entry}))
    return path


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 14), 2027),
        (date(2027, 1, 2), 2027),
        (date(2027, 11, 30), 2027),
    ],
)
def test_target_year(today, expected):
    assert target_year(today) == expected


def test_copies_local_time_duration_and_uid():
    events = build_provisional_january(january_events(), 2027, PARIS)

    assert len(events) == 31 * 5
    fajr = events[0]
    assert str(fajr["uid"]) == "mosque-20270101-fajr@mawaqit-calendar"
    assert fajr["dtstart"].dt.isoformat() == "2027-01-01T07:13:00+01:00"
    assert (fajr["dtend"].dt - fajr["dtstart"].dt).total_seconds() == 30
    assert str(fajr["summary"]) == "Fajr (provisional)"
    assert "copied from January 2026" in str(fajr["description"])


def test_refuses_incomplete_source():
    with pytest.raises(RefreshSafetyError, match=r"\[31\]"):
        build_provisional_january(january_events()[:-1], 2027, PARIS)


def test_refuses_duplicate_source():
    events = january_events()
    with pytest.raises(RefreshSafetyError, match="Duplicate"):
        build_provisional_january([*events, events[0]], 2027, PARIS)


def test_only_inserts_missing_events(registry, tmp_path):
    present = january_events(2027)[:5]
    client = FakeClient(january_events() + present)

    plan = fill_january(
        slug="mosque",
        registry_path=registry,
        plan_path=tmp_path / "plan.json",
        year=2027,
        execute=True,
        client=client,
    )

    assert plan["already_present_count"] == 5
    assert len(client.imported) == plan["insert_count"] == 150
    assert not {event["iCalUID"] for event in present} & set(client.imported)


def test_dry_run_and_rerun_insert_nothing(registry, tmp_path):
    for events, execute in (
        (january_events(), False),
        (january_events() + january_events(2027), True),
    ):
        client = FakeClient(events)
        fill_january(
            slug="mosque",
            registry_path=registry,
            plan_path=tmp_path / "plan.json",
            year=2027,
            execute=execute,
            client=client,
        )
        assert client.imported == []


def test_execute_requires_confirmation(registry, tmp_path):
    with pytest.raises(PermissionError):
        fill_all_januaries(
            registry_path=registry,
            plan_path=tmp_path / "plan.json",
            year=2027,
            execute=True,
            confirmation_token="",
        )
