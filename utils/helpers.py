"""Helper utility functions."""

import hashlib
import re
import unicodedata
from datetime import datetime, timedelta
from math import radians, cos, sin, asin, sqrt
from typing import Optional
from dateutil import parser as date_parser
from rapidfuzz import fuzz
import pytz

from config import Config, USER_PROFILE


def generate_event_id(source: str, title: str, start_time: datetime) -> str:
    """Generate a unique event ID."""
    normalized_title = normalize_text(title)
    time_str = start_time.strftime("%Y%m%d%H%M") if start_time else "unknown"
    raw = f"{source}:{normalized_title}:{time_str}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def compute_dedup_hash(title: str, start_time: datetime, venue_name: Optional[str]) -> str:
    """
    Compute a deduplication hash.
    Uses fuzzy title matching window of ±2 hours for start time.
    """
    # Normalize title
    normalized_title = normalize_text(title)
    # Round time to 2-hour window
    if start_time:
        rounded_hour = (start_time.hour // 2) * 2
        time_bucket = start_time.replace(hour=rounded_hour, minute=0, second=0, microsecond=0)
        time_str = time_bucket.strftime("%Y%m%d%H")
    else:
        time_str = "unknown"
    # Normalize venue
    venue_normalized = normalize_text(venue_name) if venue_name else "unknown"
    raw = f"{normalized_title}:{time_str}:{venue_normalized}"
    return hashlib.md5(raw.encode()).hexdigest()


def normalize_text(text: Optional[str]) -> str:
    """Normalize text for comparison."""
    if not text:
        return ""
    # Convert to lowercase
    text = text.lower()
    # Remove accents
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    # Remove special characters, keep alphanumeric and spaces
    text = re.sub(r"[^a-z0-9\s]", "", text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def calculate_distance_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance between two points using Haversine formula. Returns miles."""
    # Convert to radians
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])

    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    c = 2 * asin(sqrt(a))

    # Earth's radius in miles
    r = 3959
    return c * r


# Alias for backwards compatibility
def calculate_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance in kilometers (legacy). Use calculate_distance_miles instead."""
    return calculate_distance_miles(lat1, lon1, lat2, lon2) * 1.60934


def parse_datetime(date_str: str, timezone: str = None) -> Optional[datetime]:
    """Parse a datetime string into a datetime object."""
    if not date_str:
        return None

    tz = pytz.timezone(timezone or Config.TIMEZONE)

    try:
        dt = date_parser.parse(date_str)
        # If naive datetime, localize it
        if dt.tzinfo is None:
            dt = tz.localize(dt)
        else:
            # Convert to target timezone
            dt = dt.astimezone(tz)
        return dt
    except (ValueError, TypeError):
        return None


def is_within_availability(event_time: datetime) -> bool:
    """Check if an event time falls within the user's availability."""
    if not event_time:
        return True  # Assume available if no time specified

    availability = USER_PROFILE.get("availability", {})

    # Get day type
    day_of_week = event_time.weekday()
    is_weekend = day_of_week >= 5  # Saturday = 5, Sunday = 6

    # Get availability slots
    if is_weekend:
        slots = availability.get("weekends", [])
    else:
        slots = availability.get("weekdays", [])

    if not slots:
        return True  # No restrictions

    event_time_str = event_time.strftime("%H:%M")

    for slot in slots:
        try:
            start, end = slot.split("-")
            if start <= event_time_str <= end:
                return True
        except ValueError:
            continue

    return False


def format_price(price: Optional[float], currency: str = "USD") -> str:
    """Format price for display."""
    if price is None:
        return "Free / Unknown"
    if price == 0:
        return "Free"

    symbols = {"USD": "$", "EUR": "€", "GBP": "£"}
    symbol = symbols.get(currency, currency + " ")

    return f"{symbol}{price:.0f}" if price == int(price) else f"{symbol}{price:.2f}"


def is_similar_event(event1: dict, event2: dict, threshold: float = 85.0) -> bool:
    """Check if two events are similar (potential duplicates)."""
    # Compare titles with fuzzy matching
    title_similarity = fuzz.token_sort_ratio(
        normalize_text(event1.get("title", "")),
        normalize_text(event2.get("title", ""))
    )

    if title_similarity < threshold:
        return False

    # Check time proximity (within 2 hours)
    time1 = event1.get("start_time")
    time2 = event2.get("start_time")

    if time1 and time2:
        if isinstance(time1, str):
            time1 = parse_datetime(time1)
        if isinstance(time2, str):
            time2 = parse_datetime(time2)

        if time1 and time2:
            time_diff = abs((time1 - time2).total_seconds())
            if time_diff > 7200:  # 2 hours
                return False

    return True


def extract_city_from_address(address: str) -> Optional[str]:
    """Try to extract city name from an address string."""
    if not address:
        return None

    # Bay Area cities to look for
    bay_area_cities = [
        "San Francisco", "Oakland", "Berkeley", "San Mateo",
        "Palo Alto", "San Jose", "Mountain View", "Sunnyvale",
        "Fremont", "Hayward", "Richmond", "Alameda",
        "Sausalito", "Mill Valley", "San Rafael", "Walnut Creek",
        "Emeryville", "Daly City", "South San Francisco"
    ]

    address_lower = address.lower()

    for city in bay_area_cities:
        if city.lower() in address_lower:
            return city

    # Check for CA/California
    if "ca" in address_lower or "california" in address_lower:
        # Try to extract city before CA
        parts = re.split(r",\s*", address)
        for i, part in enumerate(parts):
            if "ca" in part.lower() and i > 0:
                return parts[i - 1].strip()

    return None
