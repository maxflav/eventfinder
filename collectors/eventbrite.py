"""Eventbrite event collector."""

import requests
from datetime import datetime, timedelta
from typing import Optional

from .base import BaseCollector, CollectorResult
from config import Config, BAY_AREA_LOCATIONS
from utils import parse_datetime


class EventbriteCollector(BaseCollector):
    """Collect events from Eventbrite API."""

    name = "eventbrite"
    source_type = "api"

    BASE_URL = "https://www.eventbriteapi.com/v3"

    def __init__(self):
        super().__init__()
        self.api_key = Config.EVENTBRITE_API_KEY

    def collect(self) -> CollectorResult:
        """Collect family-friendly events from Eventbrite."""
        if not self.api_key:
            return CollectorResult(
                source=self.name,
                success=False,
                error_message="Eventbrite API key not configured"
            )

        all_events = []

        # Search in major Bay Area cities
        for location in BAY_AREA_LOCATIONS[:4]:  # Top 4 cities
            try:
                events = self._search_events(
                    lat=location["lat"],
                    lon=location["lon"],
                    city=location["city"]
                )
                all_events.extend(events)
            except Exception as e:
                self.logger.error(f"Error fetching from {location['city']}: {e}")

        return CollectorResult(
            source=self.name,
            events=all_events,
            success=True
        )

    def _search_events(self, lat: float, lon: float, city: str) -> list[dict]:
        """Search events near a location."""
        headers = {"Authorization": f"Bearer {self.api_key}"}

        # Date range: now to 60 days out
        start_date = datetime.utcnow()
        end_date = start_date + timedelta(days=60)

        params = {
            "location.latitude": lat,
            "location.longitude": lon,
            "location.within": "25mi",
            "start_date.range_start": start_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "start_date.range_end": end_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "categories": "115,116,113",  # Family & Education, Music, Community
            "expand": "venue,ticket_availability",
        }

        events = []
        url = f"{self.BASE_URL}/events/search/"

        try:
            response = requests.get(url, headers=headers, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()

            for event in data.get("events", []):
                normalized = self._normalize_eventbrite_event(event, city)
                if normalized and self.is_family_relevant(normalized):
                    events.append(normalized)

        except requests.RequestException as e:
            self.logger.error(f"Eventbrite API error: {e}")

        return events

    def _normalize_eventbrite_event(self, event: dict, default_city: str) -> Optional[dict]:
        """Convert Eventbrite event to standard format."""
        try:
            venue = event.get("venue", {}) or {}
            start = event.get("start", {})
            end = event.get("end", {})

            # Get price info
            price = None
            ticket_required = False
            if event.get("is_free"):
                price = 0
            elif event.get("ticket_availability"):
                ticket_required = True
                min_price = event.get("ticket_availability", {}).get("minimum_ticket_price")
                if min_price:
                    price = float(min_price.get("major_value", 0))

            return {
                "title": event.get("name", {}).get("text", ""),
                "description": event.get("description", {}).get("text", ""),
                "start_time": parse_datetime(start.get("utc")),
                "end_time": parse_datetime(end.get("utc")) if end.get("utc") else None,
                "venue_name": venue.get("name"),
                "address": venue.get("address", {}).get("localized_address_display"),
                "lat": float(venue.get("latitude")) if venue.get("latitude") else None,
                "lon": float(venue.get("longitude")) if venue.get("longitude") else None,
                "city": venue.get("address", {}).get("city") or default_city,
                "price": price,
                "currency": "USD",
                "age_suitability": self._extract_age_suitability(event),
                "ticket_required": ticket_required,
                "ticket_url": event.get("url"),
                "source": self.name,
                "source_url": event.get("url"),
                "tags": self._extract_tags(event),
            }
        except Exception as e:
            self.logger.error(f"Error normalizing event: {e}")
            return None

    def _extract_age_suitability(self, event: dict) -> Optional[str]:
        """Extract age suitability from event data."""
        text = f"{event.get('name', {}).get('text', '')} {event.get('description', {}).get('text', '')}".lower()

        if any(x in text for x in ["baby", "infant", "0-2", "0-3"]):
            return "baby-friendly"
        if any(x in text for x in ["toddler", "2-5", "1-4", "preschool"]):
            return "toddler-friendly"
        if any(x in text for x in ["kid", "child", "family", "all ages"]):
            return "family-friendly"

        return None

    def _extract_tags(self, event: dict) -> list[str]:
        """Extract tags from event."""
        tags = []
        text = f"{event.get('name', {}).get('text', '')} {event.get('description', {}).get('text', '')}".lower()

        tag_keywords = {
            "music": ["music", "concert", "sing", "dance"],
            "outdoor": ["outdoor", "park", "garden", "nature"],
            "art": ["art", "craft", "creative", "painting"],
            "education": ["learn", "class", "workshop", "educational"],
            "storytime": ["story", "reading", "book"],
            "animals": ["zoo", "animal", "farm", "petting"],
            "festival": ["festival", "fair", "carnival"],
            "market": ["market", "farmers"],
        }

        for tag, keywords in tag_keywords.items():
            if any(kw in text for kw in keywords):
                tags.append(tag)

        return tags
