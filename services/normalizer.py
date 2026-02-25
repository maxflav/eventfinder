"""Event normalizer and deduplication service."""

import json
import logging
from datetime import datetime
from typing import Optional

from rapidfuzz import fuzz

from models import Event, get_session
from utils import generate_event_id, compute_dedup_hash, normalize_text

logger = logging.getLogger(__name__)


class EventNormalizer:
    """Normalize and deduplicate events."""

    def __init__(self):
        self.seen_hashes: set[str] = set()
        self._load_existing_hashes()

    def _load_existing_hashes(self):
        """Load existing event hashes from database."""
        session = get_session()
        try:
            existing = session.query(Event.dedup_hash).filter(
                Event.dedup_hash.isnot(None)
            ).all()
            self.seen_hashes = {h[0] for h in existing}
            logger.info(f"Loaded {len(self.seen_hashes)} existing event hashes")
        finally:
            session.close()

    def normalize_and_dedupe(self, events: list[dict]) -> list[dict]:
        """
        Normalize events and remove duplicates.

        Args:
            events: List of raw event dictionaries

        Returns:
            List of normalized, deduplicated events
        """
        normalized = []
        batch_hashes = set()

        for event in events:
            try:
                # Skip events without minimum required data
                if not event.get("title"):
                    continue

                # Normalize the event
                norm_event = self._normalize_event(event)
                if not norm_event:
                    continue

                # Compute dedup hash
                dedup_hash = compute_dedup_hash(
                    norm_event["title"],
                    norm_event.get("start_time"),
                    norm_event.get("venue_name")
                )

                # Check for duplicates
                if dedup_hash in self.seen_hashes or dedup_hash in batch_hashes:
                    logger.debug(f"Skipping duplicate: {norm_event['title']}")
                    continue

                # Check fuzzy duplicates within this batch
                if self._is_fuzzy_duplicate(norm_event, normalized):
                    logger.debug(f"Skipping fuzzy duplicate: {norm_event['title']}")
                    continue

                norm_event["dedup_hash"] = dedup_hash
                batch_hashes.add(dedup_hash)
                normalized.append(norm_event)

            except Exception as e:
                logger.error(f"Error normalizing event: {e}")
                continue

        logger.info(f"Normalized {len(normalized)} events from {len(events)} raw events")
        return normalized

    def _normalize_event(self, event: dict) -> Optional[dict]:
        """Normalize a single event to the standard schema."""
        try:
            # Handle start_time - could be datetime or string
            start_time = event.get("start_time")
            if start_time and isinstance(start_time, str):
                from utils import parse_datetime
                start_time = parse_datetime(start_time)

            end_time = event.get("end_time")
            if end_time and isinstance(end_time, str):
                from utils import parse_datetime
                end_time = parse_datetime(end_time)

            # Generate ID
            event_id = generate_event_id(
                event.get("source", "unknown"),
                event.get("title", ""),
                start_time or datetime.now()
            )

            # Normalize tags to JSON string
            tags = event.get("tags", [])
            if isinstance(tags, list):
                tags_json = json.dumps(tags)
            else:
                tags_json = json.dumps([])

            return {
                "id": event_id,
                "title": self._clean_text(event.get("title", "")),
                "description": self._clean_text(event.get("description")),
                "start_time": start_time,
                "end_time": end_time,
                "venue_name": self._clean_text(event.get("venue_name")),
                "address": self._clean_text(event.get("address")),
                "lat": event.get("lat"),
                "lon": event.get("lon"),
                "city": event.get("city"),
                "price": event.get("price"),
                "currency": event.get("currency", "USD"),
                "age_suitability": event.get("age_suitability"),
                "ticket_required": bool(event.get("ticket_required")),
                "ticket_url": event.get("ticket_url"),
                "source": event.get("source", "unknown"),
                "source_url": event.get("source_url"),
                "tags": tags_json,
                "relevance": event.get("relevance", 0),
                "urgent_ticket": event.get("urgent_ticket", False),
                "needs_extraction": event.get("needs_extraction", False),
            }
        except Exception as e:
            logger.error(f"Error in normalize: {e}")
            return None

    def _clean_text(self, text: Optional[str]) -> Optional[str]:
        """Clean and normalize text content."""
        if not text:
            return None

        # Remove excessive whitespace
        import re
        text = re.sub(r"\s+", " ", text).strip()

        # Limit length
        if len(text) > 5000:
            text = text[:5000] + "..."

        return text if text else None

    def _is_fuzzy_duplicate(self, event: dict, existing: list[dict], threshold: float = 85.0) -> bool:
        """Check if event is a fuzzy duplicate of any existing event."""
        event_title = normalize_text(event.get("title", ""))
        event_time = event.get("start_time")

        for existing_event in existing:
            existing_title = normalize_text(existing_event.get("title", ""))

            # Quick length check first
            len_ratio = len(event_title) / max(len(existing_title), 1)
            if len_ratio < 0.5 or len_ratio > 2.0:
                continue

            # Fuzzy title match
            similarity = fuzz.token_sort_ratio(event_title, existing_title)
            if similarity < threshold:
                continue

            # Check time proximity
            existing_time = existing_event.get("start_time")
            if event_time and existing_time:
                time_diff = abs((event_time - existing_time).total_seconds())
                if time_diff < 7200:  # Within 2 hours
                    return True
            elif not event_time and not existing_time:
                # Both missing time - consider duplicate if titles match
                return True

        return False

    def save_events(self, events: list[dict]) -> int:
        """Save normalized events to database."""
        session = get_session()
        saved_count = 0

        try:
            for event_data in events:
                try:
                    # Check if event already exists
                    existing = session.query(Event).filter(
                        Event.id == event_data["id"]
                    ).first()

                    if existing:
                        # Update existing event
                        for key, value in event_data.items():
                            if key != "id" and hasattr(existing, key):
                                setattr(existing, key, value)
                        existing.updated_at = datetime.utcnow()
                    else:
                        # Create new event
                        # Remove non-model fields
                        model_data = {k: v for k, v in event_data.items()
                                     if k != "needs_extraction" and hasattr(Event, k)}
                        event = Event(**model_data)
                        session.add(event)
                        saved_count += 1

                except Exception as e:
                    logger.error(f"Error saving event {event_data.get('id')}: {e}")
                    session.rollback()
                    continue

            session.commit()
            logger.info(f"Saved {saved_count} new events to database")

        except Exception as e:
            logger.error(f"Database error: {e}")
            session.rollback()
        finally:
            session.close()

        return saved_count
