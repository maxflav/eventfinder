"""Ticketmaster Discovery API collector for family events."""

import requests
from datetime import datetime, timedelta
from typing import Optional

from .base import BaseCollector, CollectorResult
from config import Config
from utils import parse_datetime


class TicketmasterCollector(BaseCollector):
    """Collect family events from Ticketmaster Discovery API."""

    name = "ticketmaster"
    source_type = "api"

    BASE_URL = "https://app.ticketmaster.com/discovery/v2/events.json"

    # Family-friendly genre IDs in Ticketmaster
    FAMILY_GENRES = [
        "KnvZfZ7vA1a",  # Family
        "KnvZfZ7vAv1",  # Children's Music
        "KnvZfZ7vAeJ",  # Children's Theatre
    ]

    def __init__(self):
        super().__init__()
        self.api_key = Config.TICKETMASTER_API_KEY

    def collect(self) -> CollectorResult:
        """Collect family events from Ticketmaster."""
        if not self.api_key:
            return CollectorResult(
                source=self.name,
                success=False,
                error_message="Ticketmaster API key not configured"
            )

        all_events = []

        # Search for family/kids events in Bay Area
        try:
            events = self._search_events()
            all_events.extend(events)
        except Exception as e:
            self.logger.error(f"Error fetching from Ticketmaster: {e}")
            return CollectorResult(
                source=self.name,
                success=False,
                error_message=str(e)
            )

        return CollectorResult(
            source=self.name,
            events=all_events,
            success=True
        )

    def _search_events(self) -> list[dict]:
        """Search for family events in the Bay Area."""
        events = []

        # Date range
        start_date = datetime.utcnow()
        end_date = start_date + timedelta(days=60)

        # Bay Area DMA (Designated Market Area) ID
        dma_id = "382"  # San Francisco-Oakland-San Jose DMA

        params = {
            "apikey": self.api_key,
            "dmaId": dma_id,
            "startDateTime": start_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endDateTime": end_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "size": 100,
            "sort": "date,asc",
        }

        # Search for family genre
        for genre_id in self.FAMILY_GENRES:
            try:
                genre_params = {**params, "genreId": genre_id}
                response = requests.get(self.BASE_URL, params=genre_params, timeout=30)
                response.raise_for_status()
                data = response.json()

                embedded = data.get("_embedded", {})
                for event in embedded.get("events", []):
                    normalized = self._normalize_event(event)
                    if normalized and self.is_family_relevant(normalized):
                        events.append(normalized)

            except requests.RequestException as e:
                self.logger.error(f"Ticketmaster API error for genre {genre_id}: {e}")

        # Also search with family keywords
        keywords = ["kids", "family", "children", "toddler"]
        for keyword in keywords:
            try:
                kw_params = {**params, "keyword": keyword}
                response = requests.get(self.BASE_URL, params=kw_params, timeout=30)
                response.raise_for_status()
                data = response.json()

                embedded = data.get("_embedded", {})
                for event in embedded.get("events", []):
                    normalized = self._normalize_event(event)
                    if normalized and self.is_family_relevant(normalized):
                        events.append(normalized)

            except requests.RequestException as e:
                self.logger.error(f"Ticketmaster API error for keyword {keyword}: {e}")

        return events

    def _normalize_event(self, event: dict) -> Optional[dict]:
        """Convert Ticketmaster event to standard format."""
        try:
            # Get venue info
            venues = event.get("_embedded", {}).get("venues", [])
            venue = venues[0] if venues else {}

            # Get price range
            price_ranges = event.get("priceRanges", [])
            min_price = None
            if price_ranges:
                min_price = price_ranges[0].get("min")

            # Get date/time
            dates = event.get("dates", {})
            start = dates.get("start", {})
            start_datetime = start.get("dateTime")
            if not start_datetime and start.get("localDate"):
                start_datetime = f"{start.get('localDate')}T{start.get('localTime', '00:00:00')}"

            # Get coordinates
            location = venue.get("location", {})
            lat = location.get("latitude")
            lon = location.get("longitude")

            # Get address
            address_parts = []
            if venue.get("address", {}).get("line1"):
                address_parts.append(venue["address"]["line1"])
            if venue.get("city", {}).get("name"):
                address_parts.append(venue["city"]["name"])
            if venue.get("state", {}).get("stateCode"):
                address_parts.append(venue["state"]["stateCode"])
            address = ", ".join(address_parts) if address_parts else None

            return {
                "title": event.get("name", ""),
                "description": event.get("info") or event.get("pleaseNote", ""),
                "start_time": parse_datetime(start_datetime),
                "end_time": None,
                "venue_name": venue.get("name"),
                "address": address,
                "lat": float(lat) if lat else None,
                "lon": float(lon) if lon else None,
                "city": venue.get("city", {}).get("name"),
                "price": float(min_price) if min_price else None,
                "currency": "USD",
                "age_suitability": self._get_age_suitability(event),
                "ticket_required": True,
                "ticket_url": event.get("url"),
                "source": self.name,
                "source_url": event.get("url"),
                "tags": self._extract_tags(event),
            }
        except Exception as e:
            self.logger.error(f"Error normalizing Ticketmaster event: {e}")
            return None

    def _get_age_suitability(self, event: dict) -> Optional[str]:
        """Determine age suitability from event data."""
        # Check classifications
        classifications = event.get("classifications", [])
        for classification in classifications:
            genre = classification.get("genre", {}).get("name", "").lower()
            segment = classification.get("segment", {}).get("name", "").lower()

            if "children" in genre or "family" in segment:
                return "family-friendly"

        # Check event info
        info = f"{event.get('info', '')} {event.get('name', '')}".lower()

        if any(x in info for x in ["baby", "infant", "0-2"]):
            return "baby-friendly"
        if any(x in info for x in ["toddler", "preschool"]):
            return "toddler-friendly"
        if "family" in info or "all ages" in info:
            return "family-friendly"

        return None

    def _extract_tags(self, event: dict) -> list[str]:
        """Extract tags from event classifications."""
        tags = []

        classifications = event.get("classifications", [])
        for classification in classifications:
            if classification.get("genre", {}).get("name"):
                tags.append(classification["genre"]["name"].lower())
            if classification.get("subGenre", {}).get("name"):
                tags.append(classification["subGenre"]["name"].lower())

        return list(set(tags))
