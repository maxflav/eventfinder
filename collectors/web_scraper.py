"""Web scraper collector for specific Bay Area event sources."""

import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from typing import Optional
import re
import json

from .base import BaseCollector, CollectorResult
from config import SCRAPE_SOURCES
from utils import parse_datetime, extract_city_from_address


class WebScraperCollector(BaseCollector):
    """Scrape events from known Bay Area event calendars."""

    name = "web_scraper"
    source_type = "scrape"

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    def __init__(self):
        super().__init__()

    def collect(self) -> CollectorResult:
        """Scrape events from all configured sources."""
        all_events = []

        for source in SCRAPE_SOURCES:
            try:
                events = self._scrape_source(source)
                all_events.extend(events)
                self.logger.info(f"Scraped {len(events)} events from {source['name']}")
            except Exception as e:
                self.logger.error(f"Error scraping {source['name']}: {e}")

        return CollectorResult(
            source=self.name,
            events=all_events,
            success=True
        )

    def _scrape_source(self, source: dict) -> list[dict]:
        """Scrape a single source."""
        url = source["url"]
        name = source["name"]

        # Use source-specific scrapers where available
        scrapers = {
            "FunCheapSF": self._scrape_funcheap,
            "SF Public Library": self._scrape_sfpl,
        }

        if name in scrapers:
            return scrapers[name](url, name)

        # Fall back to generic scraping
        return self._scrape_generic(url, name)

    def _scrape_funcheap(self, url: str, source_name: str) -> list[dict]:
        """Scrape FunCheapSF listings."""
        events = []

        try:
            # FunCheapSF has a family-specific page
            family_url = "https://sf.funcheap.com/category/family-kids/"
            response = requests.get(family_url, headers=self.HEADERS, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml")

            # Find event articles
            articles = soup.find_all("article", class_="post")

            for article in articles[:20]:  # Limit to recent 20
                try:
                    title_elem = article.find("h2", class_="entry-title")
                    if not title_elem:
                        continue

                    title = title_elem.get_text(strip=True)
                    link = title_elem.find("a")
                    event_url = link["href"] if link else None

                    # Get excerpt/description
                    excerpt = article.find("div", class_="entry-content")
                    description = excerpt.get_text(strip=True) if excerpt else ""

                    # Try to extract date from the content
                    date_info = self._extract_date_from_text(description)

                    events.append({
                        "title": title,
                        "description": description,
                        "start_time": date_info,
                        "venue_name": None,
                        "address": None,
                        "city": "San Francisco",
                        "price": 0 if "free" in description.lower() else None,
                        "ticket_required": False,
                        "ticket_url": event_url,
                        "source": source_name,
                        "source_url": event_url,
                        "tags": ["free"] if "free" in description.lower() else [],
                        "needs_extraction": True,  # Flag for more detailed LLM extraction
                    })
                except Exception as e:
                    self.logger.debug(f"Error parsing FunCheap article: {e}")
                    continue

        except requests.RequestException as e:
            self.logger.error(f"Error fetching FunCheapSF: {e}")

        return events

    def _scrape_sfpl(self, url: str, source_name: str) -> list[dict]:
        """Scrape SF Public Library events."""
        events = []

        try:
            # SFPL has an events API/feed
            api_url = "https://sfpl.org/events"
            response = requests.get(api_url, headers=self.HEADERS, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml")

            # Look for event listings
            event_items = soup.find_all("div", class_="views-row")

            for item in event_items[:20]:
                try:
                    title_elem = item.find("h3") or item.find("h2") or item.find(class_="event-title")
                    if not title_elem:
                        continue

                    title = title_elem.get_text(strip=True)
                    link = title_elem.find("a") or item.find("a")
                    event_url = link["href"] if link else None
                    if event_url and not event_url.startswith("http"):
                        event_url = f"https://sfpl.org{event_url}"

                    # Look for date/time
                    date_elem = item.find(class_="date") or item.find("time")
                    date_str = date_elem.get_text(strip=True) if date_elem else None

                    # Look for description
                    desc_elem = item.find(class_="description") or item.find("p")
                    description = desc_elem.get_text(strip=True) if desc_elem else ""

                    # Look for location
                    loc_elem = item.find(class_="location") or item.find(class_="branch")
                    location = loc_elem.get_text(strip=True) if loc_elem else "San Francisco Public Library"

                    events.append({
                        "title": title,
                        "description": description,
                        "start_time": parse_datetime(date_str) if date_str else None,
                        "venue_name": location,
                        "address": None,
                        "city": "San Francisco",
                        "price": 0,
                        "ticket_required": False,
                        "ticket_url": event_url,
                        "source": source_name,
                        "source_url": event_url,
                        "tags": ["library", "free", "education"],
                    })
                except Exception as e:
                    self.logger.debug(f"Error parsing SFPL event: {e}")
                    continue

        except requests.RequestException as e:
            self.logger.error(f"Error fetching SFPL: {e}")

        return events

    def _scrape_generic(self, url: str, source_name: str) -> list[dict]:
        """Generic scraper for unknown sites - returns URLs for LLM extraction."""
        events = []

        try:
            response = requests.get(url, headers=self.HEADERS, timeout=30)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "lxml")

            # Look for JSON-LD structured data first
            json_ld_scripts = soup.find_all("script", type="application/ld+json")
            for script in json_ld_scripts:
                try:
                    data = json.loads(script.string)
                    events.extend(self._parse_json_ld(data, source_name, url))
                except json.JSONDecodeError:
                    continue

            # If no structured data, look for common event patterns
            if not events:
                # Find event-like elements
                event_containers = soup.find_all(
                    ["article", "div", "li"],
                    class_=re.compile(r"event|listing|item", re.I)
                )

                for container in event_containers[:15]:
                    title_elem = container.find(["h1", "h2", "h3", "h4", "a"])
                    if not title_elem:
                        continue

                    title = title_elem.get_text(strip=True)
                    if len(title) < 5:
                        continue

                    link = container.find("a")
                    event_url = link.get("href") if link else url

                    if event_url and not event_url.startswith("http"):
                        # Make absolute URL
                        from urllib.parse import urljoin
                        event_url = urljoin(url, event_url)

                    events.append({
                        "title": title,
                        "description": container.get_text(strip=True)[:500],
                        "start_time": None,
                        "venue_name": None,
                        "city": extract_city_from_address(container.get_text()) or "San Francisco",
                        "source": source_name,
                        "source_url": event_url,
                        "needs_extraction": True,
                    })

        except requests.RequestException as e:
            self.logger.error(f"Error fetching {url}: {e}")

        return events

    def _parse_json_ld(self, data: dict | list, source_name: str, base_url: str) -> list[dict]:
        """Parse JSON-LD structured data for events."""
        events = []

        if isinstance(data, list):
            for item in data:
                events.extend(self._parse_json_ld(item, source_name, base_url))
            return events

        if not isinstance(data, dict):
            return events

        event_type = data.get("@type", "")
        if event_type == "Event" or "Event" in str(event_type):
            location = data.get("location", {})
            if isinstance(location, dict):
                venue_name = location.get("name")
                address = location.get("address")
                if isinstance(address, dict):
                    address = address.get("streetAddress", "")
            else:
                venue_name = str(location) if location else None
                address = None

            events.append({
                "title": data.get("name", ""),
                "description": data.get("description", ""),
                "start_time": parse_datetime(data.get("startDate")),
                "end_time": parse_datetime(data.get("endDate")),
                "venue_name": venue_name,
                "address": address,
                "city": extract_city_from_address(str(address)) if address else None,
                "price": self._extract_price_from_json_ld(data),
                "ticket_url": data.get("url", base_url),
                "source": source_name,
                "source_url": data.get("url", base_url),
                "tags": [],
            })

        return events

    def _extract_price_from_json_ld(self, data: dict) -> Optional[float]:
        """Extract price from JSON-LD offers."""
        offers = data.get("offers", {})
        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        if isinstance(offers, dict):
            price = offers.get("price")
            if price:
                try:
                    return float(price)
                except (ValueError, TypeError):
                    pass

        return None

    def _extract_date_from_text(self, text: str) -> Optional[datetime]:
        """Try to extract a date from text content."""
        # Common date patterns
        patterns = [
            r"(\w+ \d{1,2}, \d{4})",  # March 15, 2024
            r"(\d{1,2}/\d{1,2}/\d{4})",  # 3/15/2024
            r"(\w+ \d{1,2}(?:st|nd|rd|th)?)",  # March 15th
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match:
                return parse_datetime(match.group(1))

        return None
