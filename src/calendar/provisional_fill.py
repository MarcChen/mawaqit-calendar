"""Fill next January from this January's events, without contacting Mawaqit.

The fill only ever inserts events that are missing. It reuses the regular event
UIDs, so a later import of real times replaces the provisional events in place.
"""

import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event

from src.calendar.google_calendar import GoogleCalendarClient
from src.calendar.refresh_planner import RefreshSafetyError
from src.calendar.refresh_service import (
    _load_registry_entry,
    _plan_path_for_slug,
    _registry_slugs,
    calendar_id_from_public_ics_url,
)
from src.models.google_calendar_config import GoogleCalendarConfig

CONFIRMATION_TOKEN = "FILL-JANUARY"
DEFAULT_FILL_PLAN_PATH = Path("data/refresh_plan_january.json")
REQUIRED_PRAYERS = frozenset({"fajr", "dhuhr", "asr", "maghrib", "isha"})
UID_PATTERN = re.compile(
    r"^(?P<mosque>.+)-(?P<day>\d{8})-(?P<prayer>[a-z]+)@mawaqit-calendar$"
)


def target_year(today: date) -> int:
    """Return the January to fill: the next one in December, else this year's."""
    return today.year + 1 if today.month == 12 else today.year


def build_provisional_january(
    source_events: Sequence[Mapping], year: int, timezone: ZoneInfo
) -> list[Event]:
    """Copy last January's local prayer times to January of the given year."""
    source_year = year - 1
    prayers_by_day: dict[int, set[str]] = defaultdict(set)
    events: list[Event] = []

    for source in source_events:
        match = UID_PATTERN.match(source.get("iCalUID", ""))
        start_value = source.get("start", {}).get("dateTime")
        end_value = source.get("end", {}).get("dateTime")
        if not match or not start_value or not end_value:
            continue
        start = datetime.fromisoformat(start_value).astimezone(timezone)
        if (start.year, start.month) != (source_year, 1):
            continue
        duration = datetime.fromisoformat(end_value) - datetime.fromisoformat(
            start_value
        )
        prayer = match["prayer"]
        if prayer in prayers_by_day[start.day]:
            raise RefreshSafetyError(
                f"Duplicate source event for {prayer} on {start.date()}."
            )
        prayers_by_day[start.day].add(prayer)

        new_start = start.replace(year=year)
        event = Event()
        event.add(
            "uid", f"{match['mosque']}-{new_start:%Y%m%d}-{prayer}@mawaqit-calendar"
        )
        event.add("dtstart", new_start)
        event.add("dtend", new_start + duration)
        event.add("summary", f"{prayer.title()} (provisional)")
        event.add(
            "description",
            f"{source.get('description', 'Prayer time')}\n"
            f"Provisional: copied from January {source_year}. "
            "Check the mosque's own timetable, especially for Fajr.",
        )
        if source.get("location"):
            event.add("location", source["location"])
        events.append(event)

    incomplete = [
        day for day in range(1, 32) if not REQUIRED_PRAYERS <= prayers_by_day[day]
    ]
    if incomplete:
        raise RefreshSafetyError(
            f"January {source_year} is incomplete on days {incomplete}."
        )
    return events


def _list_january(client: GoogleCalendarClient, calendar_id: str, year: int):
    # One day of margin on each side covers every timezone offset.
    return client.list_events(
        calendar_id,
        time_min=f"{date(year, 1, 1) - timedelta(days=1)}T00:00:00Z",
        time_max=f"{date(year, 2, 1) + timedelta(days=1)}T00:00:00Z",
    )


def fill_january(
    *,
    slug: str,
    registry_path: Path,
    plan_path: Path,
    year: int,
    execute: bool = False,
    client: GoogleCalendarClient | None = None,
) -> dict:
    """Insert the missing provisional events for one mosque's January."""
    metadata = _load_registry_entry(registry_path, slug)
    calendar_id = calendar_id_from_public_ics_url(metadata["calendarUrl"])
    if not calendar_id:
        raise ValueError(f"Could not parse the calendar ID for {slug}")
    timezone = ZoneInfo(metadata["timezone"])
    client = client or GoogleCalendarClient(GoogleCalendarConfig())

    events = build_provisional_january(
        _list_january(client, calendar_id, year - 1), year, timezone
    )
    existing_uids = {
        event.get("iCalUID") for event in _list_january(client, calendar_id, year)
    }
    missing = [event for event in events if str(event["uid"]) not in existing_uids]

    calendar = Calendar()
    for event in missing:
        calendar.add_component(event)
    ics_path = plan_path.with_suffix(".ics")
    ics_path.parent.mkdir(parents=True, exist_ok=True)
    ics_path.write_bytes(calendar.to_ical())

    plan = {
        "slug": slug,
        "calendar_id": calendar_id,
        "source": f"January {year - 1}",
        "target": f"January {year}",
        "planned_count": len(events),
        "already_present_count": len(events) - len(missing),
        "insert_count": len(missing),
        "insert_uids": [str(event["uid"]) for event in missing],
    }
    plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    if execute and missing:
        client.add_events_from_ics_batch(calendar_id, str(ics_path))
    return plan


def fill_all_januaries(
    *,
    registry_path: Path,
    plan_path: Path,
    year: int,
    execute: bool,
    confirmation_token: str,
) -> list[dict]:
    """Run the January fill for every mosque in the registry."""
    if execute and confirmation_token != CONFIRMATION_TOKEN:
        raise PermissionError(f"Expected confirmation token: {CONFIRMATION_TOKEN}")
    slugs = _registry_slugs(registry_path)
    if not slugs:
        raise ValueError("The active registry contains no mosques.")
    return [
        fill_january(
            slug=slug,
            registry_path=registry_path,
            plan_path=_plan_path_for_slug(plan_path, slug),
            year=year,
            execute=execute,
        )
        for slug in slugs
    ]
