"""LLM-based relevance scoring for events."""

import json
import logging
from typing import Optional

from config import Config, USER_PROFILE
from services.llm import get_llm_client
from utils import calculate_distance_miles, is_within_availability

logger = logging.getLogger(__name__)


class RelevanceScorer:
    """Score events for relevance to user profile using LLM."""

    def __init__(self):
        self.llm = get_llm_client()
        self.user_profile = USER_PROFILE

    def score_events(self, events: list[dict]) -> list[dict]:
        """
        Score a list of events for relevance.

        Args:
            events: List of normalized event dictionaries

        Returns:
            List of events with relevance scores and updated tags
        """
        scored_events = []

        for event in events:
            try:
                # First, apply rule-based filters
                prelim_score = self._preliminary_score(event)

                if prelim_score < 20:
                    # Too far away or wrong time - skip LLM scoring
                    event["relevance"] = prelim_score
                    scored_events.append(event)
                    continue

                # Get LLM relevance score
                llm_result = self._llm_score(event)

                if llm_result:
                    # Combine scores (weighted average)
                    final_score = int(0.3 * prelim_score + 0.7 * llm_result["relevance"])
                    event["relevance"] = final_score

                    # Update tags and age suitability from LLM
                    if llm_result.get("tags"):
                        existing_tags = json.loads(event.get("tags", "[]"))
                        combined_tags = list(set(existing_tags + llm_result["tags"]))
                        event["tags"] = json.dumps(combined_tags)

                    if llm_result.get("age_suitability"):
                        event["age_suitability"] = llm_result["age_suitability"]
                else:
                    event["relevance"] = prelim_score

                scored_events.append(event)

            except Exception as e:
                logger.error(f"Error scoring event {event.get('title')}: {e}")
                event["relevance"] = 50  # Default middle score
                scored_events.append(event)

        # Sort by relevance
        scored_events.sort(key=lambda x: x.get("relevance", 0), reverse=True)

        return scored_events

    def _preliminary_score(self, event: dict) -> int:
        """
        Calculate preliminary score based on rules.

        Returns score 0-100.
        """
        score = 50  # Start at middle

        # Distance check (in miles)
        if event.get("lat") and event.get("lon"):
            distance = calculate_distance_miles(
                self.user_profile["home_lat"],
                self.user_profile["home_lon"],
                event["lat"],
                event["lon"]
            )
            if distance > self.user_profile["radius_miles"]:
                return 10  # Too far
            elif distance < 5:
                score += 15  # Very close
            elif distance < 15:
                score += 10  # Reasonably close

        # Time availability check
        if event.get("start_time"):
            if is_within_availability(event["start_time"]):
                score += 10
            else:
                score -= 15  # During unavailable time

        # Price check
        if event.get("price") is not None:
            if event["price"] == 0:
                score += 10  # Free is great
            elif event["price"] > 50:
                score -= 5  # Expensive

        # Age suitability check
        age_suit = event.get("age_suitability", "").lower()
        child_age = self.user_profile["family"]["child_age_years"]

        if child_age <= 3:
            if "baby" in age_suit or "toddler" in age_suit:
                score += 20
            elif "family" in age_suit:
                score += 10
        elif child_age <= 6:
            if "toddler" in age_suit or "family" in age_suit:
                score += 15

        # Keyword matching
        text = f"{event.get('title', '')} {event.get('description', '')}".lower()
        interests = self.user_profile.get("interests", [])
        avoid = self.user_profile.get("avoid", [])

        for interest in interests:
            if interest.lower() in text:
                score += 5

        for item in avoid:
            if item.lower() in text:
                score -= 10

        return max(0, min(100, score))

    def _llm_score(self, event: dict) -> Optional[dict]:
        """Get LLM-based relevance score."""
        if not self.llm.is_configured:
            return None

        child_age = self.user_profile['family']['child_age_years']

        # Prepare event summary
        event_summary = f"""
Title: {event.get('title', 'Unknown')}
Description: {event.get('description', 'No description')[:500]}
Date/Time: {event.get('start_time', 'Unknown')}
Venue: {event.get('venue_name', 'Unknown')} in {event.get('city', 'Unknown')}
Price: {'Free' if event.get('price') == 0 else f"${event.get('price')}" if event.get('price') else 'Unknown'}
Current Age Suitability: {event.get('age_suitability', 'Unknown')}
"""

        # Prepare user profile summary
        availability = self.user_profile['availability']
        profile_summary = f"""
Parent with a {child_age:.1f}-year-old child
Location: San Francisco Bay Area
Interests: {', '.join(self.user_profile['interests'][:10])}
Weekday availability: {availability.get('weekdays', ['flexible'])}
Weekend availability: {availability.get('weekends', ['flexible'])}
Avoids: {', '.join(self.user_profile['avoid'])}
"""

        prompt = f"""Rate how relevant this event is for this parent.

USER PROFILE:
{profile_summary}

EVENT:
{event_summary}

Respond with JSON only:
{{
  "relevance": <0-100 score>,
  "tags": [<relevant tags like "toddler", "outdoor", "music", "free", "educational">],
  "age_suitability": "<baby-friendly|toddler-friendly|family-friendly|not-suitable|null>",
  "reasoning": "<one sentence explanation>"
}}"""

        try:
            content = self.llm.complete(
                prompt=prompt,
                system="You are a family event relevance scorer. Rate events based on how suitable they are for the given family profile. Be strict - only give high scores (70+) to events clearly suitable for toddlers/young children.",
                temperature=0.1,
                max_tokens=300,
            )

            if not content:
                return None

            # Clean up response
            content = content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
            if content.endswith("```"):
                content = content[:-3]

            result = json.loads(content)
            return result

        except Exception as e:
            logger.error(f"LLM scoring error: {e}")
            return None

    def get_top_events(self, events: list[dict], limit: int = 12) -> list[dict]:
        """Get top N events by relevance score."""
        sorted_events = sorted(
            events,
            key=lambda x: x.get("relevance", 0),
            reverse=True
        )
        return sorted_events[:limit]
