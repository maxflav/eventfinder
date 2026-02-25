"""Base collector class for all event sources."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class CollectorResult:
    """Result from a collector run."""

    source: str
    events: list[dict] = field(default_factory=list)
    success: bool = True
    error_message: Optional[str] = None
    fetched_at: datetime = field(default_factory=datetime.utcnow)

    @property
    def event_count(self) -> int:
        return len(self.events)


class BaseCollector(ABC):
    """Base class for all event collectors."""

    name: str = "base"
    source_type: str = "unknown"

    def __init__(self):
        self.logger = logging.getLogger(f"collector.{self.name}")

    @abstractmethod
    def collect(self) -> CollectorResult:
        """
        Collect events from the source.

        Returns:
            CollectorResult with list of events in normalized format.
        """
        pass

    def normalize_event(self, raw_event: dict) -> dict:
        """
        Convert a raw event to the standard event schema.
        Override in subclasses for source-specific normalization.
        """
        return {
            "title": raw_event.get("title", ""),
            "description": raw_event.get("description"),
            "start_time": raw_event.get("start_time"),
            "end_time": raw_event.get("end_time"),
            "venue_name": raw_event.get("venue_name"),
            "address": raw_event.get("address"),
            "lat": raw_event.get("lat"),
            "lon": raw_event.get("lon"),
            "city": raw_event.get("city"),
            "price": raw_event.get("price"),
            "currency": raw_event.get("currency", "USD"),
            "age_suitability": raw_event.get("age_suitability"),
            "ticket_required": raw_event.get("ticket_required", False),
            "ticket_url": raw_event.get("ticket_url"),
            "source": self.name,
            "source_url": raw_event.get("source_url"),
            "tags": raw_event.get("tags", []),
        }

    def is_family_relevant(self, event: dict) -> bool:
        """Quick check if event might be family-relevant based on keywords."""
        family_keywords = [
            "family", "kid", "child", "toddler", "baby", "parent",
            "storytime", "story time", "puppet", "farm", "zoo",
            "playground", "park", "music", "craft", "art",
            "festival", "fair", "market", "outdoor", "nature",
            "museum", "aquarium", "garden", "dance", "sing"
        ]

        exclude_keywords = [
            "21+", "18+", "adults only", "bar", "nightclub",
            "wine tasting", "beer", "cocktail", "after dark"
        ]

        text = f"{event.get('title', '')} {event.get('description', '')}".lower()

        # Check exclusions first
        for keyword in exclude_keywords:
            if keyword in text:
                return False

        # Check for family relevance
        for keyword in family_keywords:
            if keyword in text:
                return True

        # Default to including (will be filtered by relevance scoring later)
        return True
