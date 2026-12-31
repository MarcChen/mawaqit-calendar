from collections.abc import Mapping
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from src.models.mosque import Mosque, MosqueMetadata
from src.models.prayer_time import PrayerTime
from src.scrapers.base_scraper import BaseScraper
from src.scrapers.calendar_validation import MawaqitDataError, validate_calendar_year

CONF_DATA_READY = (
    "() => typeof confData !== 'undefined' && Array.isArray(confData?.calendar)"
)


class MawaqitScraper(BaseScraper):
    def extract_conf_data(self, url: str) -> dict[str, Any]:
        """Load the mosque page in headless Chromium and read its confData object.

        The HTML no longer contains confData; the page's own scripts create it.
        """
        self.logger.info("Loading %s", url)
        self._random_delay()
        timeout_ms = self.timeout * 1000
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    page = browser.new_page()
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    page.wait_for_function(CONF_DATA_READY, timeout=timeout_ms)
                    return page.evaluate("() => confData")
                finally:
                    browser.close()
        except PlaywrightError as error:
            raise MawaqitDataError(
                f"Could not read confData from {url}: {error}"
            ) from error

    def create_mosque_metadata(self, data: Mapping[str, Any]) -> MosqueMetadata:
        """Create MosqueMetadata from a registry entry."""
        return MosqueMetadata(
            parking=data.get("parking"),
            ablutions=data.get("ablutions"),
            ramadanMeal=data.get("ramadanMeal"),
            otherInfo=data.get("otherInfo"),
            womenSpace=data.get("womenSpace"),
            janazaPrayer=data.get("janazaPrayer"),
            aidPrayer=data.get("aidPrayer"),
            adultCourses=data.get("adultCourses"),
            childrenCourses=data.get("childrenCourses"),
            handicapAccessibility=data.get("handicapAccessibility"),
            paymentWebsite=data.get("paymentWebsite"),
            countryCode=data.get("countryCode"),
            timezone=data.get("timezone"),
            image=data.get("image"),
            interiorPicture=data.get("interiorPicture"),
            exteriorPicture=data.get("exteriorPicture"),
            shuruq=data.get("shuruq"),
        )

    def scrape(self, registry_entry: Mapping[str, Any], year: int) -> Mosque:
        """Scrape one mosque's prayer times for the given year.

        Args:
            registry_entry: Mosque details from the registry. confData no longer
                includes the name, location or timezone.
            year: Year the calendar must match.

        Raises:
            MawaqitDataError: If the data is missing, incomplete or for another year.
        """
        timezone = ZoneInfo(registry_entry["timezone"])

        calendar = self.extract_conf_data(registry_entry["url"])["calendar"]
        validate_calendar_year(calendar, year, timezone)

        return Mosque(
            latitude=registry_entry["latitude"],
            longitude=registry_entry["longitude"],
            name=registry_entry["name"],
            url=registry_entry["url"],
            label=registry_entry.get("label"),
            logo=registry_entry.get("logo"),
            site=registry_entry.get("site"),
            association=registry_entry.get("association"),
            steamUrl=registry_entry.get("steamUrl"),
            scrapedAt=datetime.now(timezone),
            prayerTime=PrayerTime.from_calendar_data(calendar, year),
            metadata=self.create_mosque_metadata(registry_entry),
        )
