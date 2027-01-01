import json
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from src.calendar import refresh_service
from src.scrapers.calendar_validation import CalendarYearError, MawaqitDataError
from src.scrapers.mawaqit_scraper import MawaqitScraper
from tests.test_scrapers.test_calendar_validation import make_calendar

ENTRY = {
    "name": "Mosquée ANNOUR",
    "url": "https://mawaqit.net/fr/annour-ivry-sur-seine",
    "latitude": 48.8,
    "longitude": 2.4,
    "timezone": "Europe/Paris",
    "calendarUrl": (
        "https://calendar.google.com/calendar/ical/"
        "calendar-id%40group.calendar.google.com/public/basic.ics"
    ),
}


@pytest.fixture
def published_2026(monkeypatch):
    # Like the live page: only the calendar, no name, location or timezone.
    monkeypatch.setattr(
        MawaqitScraper,
        "extract_conf_data",
        lambda self, url: {"calendar": make_calendar(2026)},
    )


@pytest.fixture
def chromium_installed():
    with sync_playwright() as playwright:
        if not Path(playwright.chromium.executable_path).exists():
            pytest.skip("Chromium is not installed")


def test_extract_conf_data_waits_for_the_page_script(chromium_installed):
    url = (
        "data:text/html,<script>let confData;"
        "setTimeout(() => { confData = {calendar: [{'1': ['07:14']}]}; }, 200);"
        "</script>"
    )

    conf_data = MawaqitScraper(delay_range=(0, 0)).extract_conf_data(url)

    assert conf_data == {"calendar": [{"1": ["07:14"]}]}


def test_extract_conf_data_fails_when_the_page_has_none(chromium_installed):
    scraper = MawaqitScraper(delay_range=(0, 0), timeout=1)

    with pytest.raises(MawaqitDataError, match="Could not read confData"):
        scraper.extract_conf_data("data:text/html,<p>No data</p>")


def test_scrape_takes_mosque_details_from_the_registry(published_2026):
    mosque = MawaqitScraper().scrape(ENTRY, 2026)

    assert mosque.id == "annour_ivry_sur_seine"
    assert mosque.year == 2026
    assert mosque.metadata.timezone == "Europe/Paris"
    assert mosque.prayer_time.get_prayer_time(7, 1).dhuhr == "14:00"


def test_wrong_year_stops_before_files_or_google(published_2026, monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise AssertionError("Google Calendar must not be contacted")

    monkeypatch.setattr(refresh_service, "GoogleCalendarClient", fail)
    monkeypatch.setattr(refresh_service, "CALENDAR_DIR", str(tmp_path / "calendars"))
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"mosque": ENTRY}), encoding="utf-8")

    with pytest.raises(CalendarYearError):
        refresh_service.build_refresh_plan(
            slug="mosque",
            registry_path=registry_path,
            plan_path=tmp_path / "plan.json",
            execute=True,
            confirmation_token="REFRESH-mosque",
            year=2027,
        )

    assert [path.name for path in tmp_path.iterdir()] == ["registry.json"]


def test_create_mosque_metadata_extracts_shuruq():
    scraper = MawaqitScraper(delay_range=(0, 0))
    data = {"parking": True, "shuruq": "07:37", "countryCode": "FR"}
    metadata = scraper.create_mosque_metadata(data)
    assert metadata.shuruq == "07:37"
    assert metadata.parking is True
    assert metadata.country_code == "FR"
