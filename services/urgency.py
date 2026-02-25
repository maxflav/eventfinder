"""Urgency detection engine for events that need early ticket purchase."""

import logging
from datetime import datetime, timedelta
from typing import Optional

from config import URGENT_KEYWORDS, HIGH_DEMAND_VENUES
from models import Event, get_session

logger = logging.getLogger(__name__)


class UrgencyDetector:
    """Detect events that require early ticket purchase."""

    def __init__(self):
        self.urgent_keywords = [kw.lower() for kw in URGENT_KEYWORDS]
        self.high_demand_venues = [v.lower() for v in HIGH_DEMAND_VENUES]
        self._load_historical_data()

    def _load_historical_data(self):
        """Load historical event data to detect recurring popular events."""
        self.historical_events = set()
        session = get_session()
        try:
            # Get events from last year that had urgency flags
            one_year_ago = datetime.utcnow() - timedelta(days=365)
            historical = session.query(Event.title).filter(
                Event.created_at >= one_year_ago,
                Event.urgent_ticket == True
            ).all()
            self.historical_events = {h[0].lower() for h in historical}
            logger.info(f"Loaded {len(self.historical_events)} historical urgent events")
        except Exception as e:
            logger.error(f"Error loading historical data: {e}")
        finally:
            session.close()

    def detect_urgency(self, events: list[dict]) -> list[dict]:
        """
        Detect which events should have urgent_ticket flag.

        Args:
            events: List of event dictionaries

        Returns:
            Same list with urgent_ticket field updated
        """
        for event in events:
            event["urgent_ticket"] = self._is_urgent(event)

        return events

    def _is_urgent(self, event: dict) -> bool:
        """
        Determine if an event needs early ticket purchase.

        Rules:
        1. Ticket required AND price > 0
        2. Event is more than 7 days away (gives time to buy)
        3. One of:
           - Contains urgent keywords (baby rave, Lenny Pearce, etc.)
           - At a high-demand venue
           - Matches a historically popular event
           - Limited run / one-time event detected
        """
        # Must have ticket requirement
        if not event.get("ticket_required"):
            return False

        # Must have a price (paid event)
        price = event.get("price")
        if price is None or price == 0:
            return False

        # Must be in the future (>7 days away)
        start_time = event.get("start_time")
        if start_time:
            if isinstance(start_time, str):
                from utils import parse_datetime
                start_time = parse_datetime(start_time)
            if start_time:
                days_until = (start_time - datetime.now()).days
                if days_until < 7:
                    return False  # Too soon for "advance notice"

        # Check urgency signals
        text = f"{event.get('title', '')} {event.get('description', '')}".lower()
        venue = (event.get("venue_name") or "").lower()

        # Check urgent keywords
        for keyword in self.urgent_keywords:
            if keyword in text:
                logger.info(f"Urgent keyword '{keyword}' found in: {event.get('title')}")
                return True

        # Check high-demand venues
        for venue_name in self.high_demand_venues:
            if venue_name in venue:
                logger.info(f"High-demand venue '{venue_name}' found: {event.get('title')}")
                return True

        # Check historical events (similar titles from last year)
        title_lower = event.get("title", "").lower()
        for hist_title in self.historical_events:
            # Simple substring match for now
            if len(hist_title) > 10 and hist_title in title_lower:
                logger.info(f"Historical match found for: {event.get('title')}")
                return True

        # Check for limited/one-time event signals
        limited_signals = [
            "one night only",
            "limited tickets",
            "limited capacity",
            "sells out",
            "sold out last",
            "final show",
            "only performance",
            "limited seating",
            "small venue",
            "intimate",
        ]
        for signal in limited_signals:
            if signal in text:
                logger.info(f"Limited event signal '{signal}' in: {event.get('title')}")
                return True

        return False

    def get_urgent_events(self, events: list[dict]) -> list[dict]:
        """Get only events marked as urgent."""
        return [e for e in events if e.get("urgent_ticket")]

    def get_new_urgent_events(self, events: list[dict]) -> list[dict]:
        """Get urgent events that haven't been notified yet."""
        session = get_session()
        new_urgent = []

        try:
            from models import NotificationSent

            for event in events:
                if not event.get("urgent_ticket"):
                    continue

                # Check if already notified
                existing = session.query(NotificationSent).filter(
                    NotificationSent.event_id == event.get("id"),
                    NotificationSent.notification_type == "alert"
                ).first()

                if not existing:
                    new_urgent.append(event)

        except Exception as e:
            logger.error(f"Error checking notification history: {e}")
        finally:
            session.close()

        return new_urgent
