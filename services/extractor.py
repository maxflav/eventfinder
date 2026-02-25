"""LLM-based event extraction from unstructured content."""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

import requests

from config import Config, UPCOMING_TICKET_KEYWORDS
from services.llm import get_llm_client

logger = logging.getLogger(__name__)


class LLMEventExtractor:
    """Extract structured event data from unstructured text using LLM."""

    def __init__(self):
        self.llm = get_llm_client()

    def extract_events_from_text(self, text: str, source_url: str = None) -> list[dict]:
        """
        Extract events from unstructured text content.

        Args:
            text: Raw text content (from web page, search snippet, etc.)
            source_url: URL where the content was found

        Returns:
            List of extracted event dictionaries
        """
        if not self.llm.is_configured:
            logger.error("LLM client not configured")
            return []

        if not text or len(text) < 50:
            return []

        # Truncate text if too long
        max_chars = 12000
        if len(text) > max_chars:
            text = text[:max_chars] + "\n[Content truncated]"

        today = datetime.now().strftime("%Y-%m-%d")
        end_date = (datetime.now() + timedelta(days=60)).strftime("%Y-%m-%d")

        prompt = f"""Extract family-friendly events from the following text. Focus on events in the San Francisco Bay Area (SF, Oakland, Berkeley, Peninsula, North Bay).

Today's date: {today}
Only extract events between {today} and {end_date}.

For each event found, extract:
- title: Event name
- description: Brief description (1-2 sentences)
- start_date: Date in YYYY-MM-DD format
- start_time: Time in HH:MM format (24h) if available
- venue_name: Name of venue/location
- address: Full address if available
- city: City name
- price: Number (0 for free) or null if unknown
- ticket_required: true/false
- ticket_url: URL to buy tickets if mentioned
- age_suitability: "baby-friendly", "toddler-friendly", "family-friendly", or null
- tags: Array of relevant tags like ["music", "outdoor", "free", "market", "festival"]
- tickets_not_yet_available: true if tickets haven't gone on sale yet

Return a JSON array of events. If no relevant family events are found, return an empty array [].

TEXT CONTENT:
{text}

Respond with ONLY valid JSON, no explanation:"""

        try:
            content = self.llm.complete(
                prompt=prompt,
                system="You are an event data extraction assistant. Extract structured event information from text and return valid JSON only.",
                temperature=0.1,
                max_tokens=2000,
            )

            if not content:
                return []

            # Clean up response - remove markdown code blocks if present
            content = content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            if content.endswith("```"):
                content = content[:-3]

            events = json.loads(content)

            if not isinstance(events, list):
                events = [events] if events else []

            # Add source info to each event
            for event in events:
                event["source"] = "llm_extraction"
                event["source_url"] = source_url

                # Convert date/time strings to datetime
                if event.get("start_date"):
                    time_str = event.get("start_time", "12:00")
                    try:
                        event["start_time"] = datetime.strptime(
                            f"{event['start_date']} {time_str}",
                            "%Y-%m-%d %H:%M"
                        )
                    except ValueError:
                        event["start_time"] = None
                    del event["start_date"]

            logger.info(f"Extracted {len(events)} events from text")
            return events

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            return []
        except Exception as e:
            logger.error(f"LLM extraction error: {e}")
            return []

    def extract_from_url(self, url: str) -> list[dict]:
        """Fetch a URL and extract events from its content."""
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
            }
            response = requests.get(url, headers=headers, timeout=15)
            response.raise_for_status()

            # Convert HTML to text
            from bs4 import BeautifulSoup
            import html2text

            soup = BeautifulSoup(response.text, "lxml")

            # Remove script and style elements
            for element in soup(["script", "style", "nav", "footer"]):
                element.decompose()

            # Convert to text
            h = html2text.HTML2Text()
            h.ignore_links = False
            h.ignore_images = True
            text = h.handle(str(soup))

            return self.extract_events_from_text(text, url)

        except Exception as e:
            logger.error(f"Error fetching URL {url}: {e}")
            return []

    def batch_extract(self, items: list[dict], max_items: int = 20) -> list[dict]:
        """
        Extract events from multiple items.

        Args:
            items: List of dicts with 'url' or 'text' and optionally 'snippet'
            max_items: Maximum number of items to process

        Returns:
            List of extracted events
        """
        all_events = []

        for item in items[:max_items]:
            try:
                if item.get("needs_extraction"):
                    # Has a URL to fetch
                    if item.get("source_url"):
                        events = self.extract_from_url(item["source_url"])
                        all_events.extend(events)
                    # Or has snippet text
                    elif item.get("snippet"):
                        events = self.extract_events_from_text(
                            item["snippet"],
                            item.get("url")
                        )
                        all_events.extend(events)
            except Exception as e:
                logger.error(f"Error processing item: {e}")
                continue

        return all_events

    def check_upcoming_tickets(self, event: dict) -> bool:
        """Check if event mentions tickets coming soon (not yet on sale)."""
        text = f"{event.get('title', '')} {event.get('description', '')}".lower()

        for keyword in UPCOMING_TICKET_KEYWORDS:
            if keyword in text:
                return True

        return event.get("tickets_not_yet_available", False)
