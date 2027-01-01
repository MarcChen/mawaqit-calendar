"""Checks that a Mawaqit calendar is complete and belongs to the expected year.

Mawaqit does not label its calendar with a year. The daylight-saving changes are
the only visible marker: their dates move every year, and the published local
times jump by about an hour on those days.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

MIN_CLOCK_CHANGE_MINUTES = 45


class MawaqitDataError(RuntimeError):
    """Raised when Mawaqit data is missing, malformed or incomplete."""


class CalendarYearError(MawaqitDataError):
    """Raised when the calendar cannot be confirmed to match the target year."""


def _minutes(value: str) -> int:
    parsed = datetime.strptime(value, "%H:%M")
    return parsed.hour * 60 + parsed.minute


def _days_of_year(year: int) -> list[date]:
    start = date(year, 1, 1)
    return [
        start + timedelta(days=offset)
        for offset in range((date(year + 1, 1, 1) - start).days)
    ]


def _times_by_date(
    calendar: Sequence[Mapping[str, Sequence[str]]], year: int
) -> dict[date, list[int]]:
    if not isinstance(calendar, list) or len(calendar) != 12:
        raise MawaqitDataError("Expected a Mawaqit calendar with 12 months.")

    result: dict[date, list[int]] = {}
    for day in _days_of_year(year):
        times = calendar[day.month - 1].get(str(day.day))
        if not times:
            raise MawaqitDataError(f"Mawaqit has no prayer times for {day}.")
        if len(times) not in (5, 6):
            raise MawaqitDataError(f"Expected 5 or 6 times for {day}: {times}")
        try:
            result[day] = [_minutes(value) for value in times]
        except (TypeError, ValueError) as error:
            raise MawaqitDataError(f"Invalid time for {day}: {times}") from error
    return result


def _published_clock_changes(times: Mapping[date, list[int]]) -> dict[date, int]:
    """Return {date: +1 or -1} for each day the published times jump an hour."""
    changes: dict[date, int] = {}
    days = sorted(times)
    for previous, current in zip(days, days[1:], strict=False):
        if len(times[previous]) != len(times[current]):
            raise MawaqitDataError(f"The number of times changes on {current}.")
        # The median ignores a single prayer being moved by the mosque.
        jump = median(
            after - before
            for before, after in zip(times[previous], times[current], strict=True)
        )
        if abs(jump) >= MIN_CLOCK_CHANGE_MINUTES:
            changes[current] = 1 if jump > 0 else -1
    return changes


def _expected_clock_changes(year: int, timezone: ZoneInfo) -> dict[date, int]:
    changes: dict[date, int] = {}
    days = _days_of_year(year)
    for previous, current in zip(days, days[1:], strict=False):
        before = datetime.combine(previous, time(12), tzinfo=timezone).utcoffset()
        after = datetime.combine(current, time(12), tzinfo=timezone).utcoffset()
        if before != after:
            changes[current] = 1 if after > before else -1
    return changes


def _describe(changes: Mapping[date, int]) -> str:
    return ", ".join(f"{day:%d %B}" for day in sorted(changes)) or "none"


def validate_calendar_year(
    calendar: Sequence[Mapping[str, Sequence[str]]], year: int, timezone: ZoneInfo
) -> None:
    """Raise unless the calendar is complete and its clock changes match the year."""
    times = _times_by_date(calendar, year)
    expected = _expected_clock_changes(year, timezone)
    if not expected:
        raise CalendarYearError(
            f"Cannot confirm the calendar is for {year}: {timezone.key} has no "
            "clock changes that year."
        )
    published = _published_clock_changes(times)
    if published != expected:
        raise CalendarYearError(
            f"The Mawaqit calendar is not for {year}: its clock changes are on "
            f"{_describe(published)}, but {timezone.key} changes on "
            f"{_describe(expected)}."
        )
