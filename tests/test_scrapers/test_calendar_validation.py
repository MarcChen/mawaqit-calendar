from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.calendar_validation import (
    CalendarYearError,
    MawaqitDataError,
    validate_calendar_year,
)

PARIS = ZoneInfo("Europe/Paris")


def make_calendar(year: int, timezone: ZoneInfo = PARIS) -> list[dict[str, list[str]]]:
    """Build a calendar with fixed UTC times, plus the 29 February Mawaqit includes."""
    calendar: list[dict[str, list[str]]] = [{} for _ in range(12)]
    day = date(year, 1, 1)
    while day.year == year:
        calendar[day.month - 1][str(day.day)] = [
            datetime(day.year, day.month, day.day, hour, tzinfo=UTC)
            .astimezone(timezone)
            .strftime("%H:%M")
            for hour in (5, 7, 12, 14, 17, 19)
        ]
        day += timedelta(days=1)
    calendar[1].setdefault("29", calendar[1]["28"])
    return calendar


@pytest.mark.parametrize("year", [2026, 2027, 2028])
def test_accepts_the_matching_year(year):
    validate_calendar_year(make_calendar(year), year, PARIS)


@pytest.mark.parametrize(("published", "target"), [(2026, 2027), (2027, 2026)])
def test_rejects_an_adjacent_year(published, target):
    with pytest.raises(CalendarYearError, match=f"not for {target}"):
        validate_calendar_year(make_calendar(published), target, PARIS)


def test_error_names_both_sets_of_clock_changes():
    with pytest.raises(CalendarYearError) as error:
        validate_calendar_year(make_calendar(2026), 2027, PARIS)

    assert "29 March, 25 October" in str(error.value)
    assert "28 March, 31 October" in str(error.value)


def test_rejects_a_calendar_without_clock_changes():
    calendar = make_calendar(2026, ZoneInfo("UTC"))
    with pytest.raises(CalendarYearError, match="none"):
        validate_calendar_year(calendar, 2026, PARIS)


def test_rejects_a_timezone_without_clock_changes():
    dubai = ZoneInfo("Asia/Dubai")
    with pytest.raises(CalendarYearError, match="Cannot confirm"):
        validate_calendar_year(make_calendar(2026, dubai), 2026, dubai)


def test_ignores_one_prayer_moving_by_an_hour():
    calendar = make_calendar(2026)
    calendar[5]["10"][5] = "22:30"
    validate_calendar_year(calendar, 2026, PARIS)


def test_rejects_a_missing_day():
    calendar = make_calendar(2026)
    del calendar[6]["14"]
    with pytest.raises(MawaqitDataError, match="2026-07-14"):
        validate_calendar_year(calendar, 2026, PARIS)


@pytest.mark.parametrize(
    "times",
    [
        ["07:14", "08:44", "12:57", "14:46", "17:06", "25:00"],
        ["07:14", "08:44", "12:57", "14:46", "17:06", None],
        ["07:14", "12:57"],
    ],
)
def test_rejects_malformed_times(times):
    calendar = make_calendar(2026)
    calendar[0]["1"] = times
    with pytest.raises(MawaqitDataError, match="2026-01-01"):
        validate_calendar_year(calendar, 2026, PARIS)


@pytest.mark.parametrize("calendar", [None, [], [{}] * 11])
def test_rejects_an_incomplete_calendar(calendar):
    with pytest.raises(MawaqitDataError, match="12 months"):
        validate_calendar_year(calendar, 2026, PARIS)
