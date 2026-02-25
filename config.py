"""Configuration management for Bay Area Family Events Notifier."""

import os
import json
from pathlib import Path
from datetime import datetime, date
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Base paths
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)


def parse_availability(availability_str: str) -> dict:
    """Parse availability JSON from environment variable."""
    default = {
        "weekdays": ["17:00-19:30"],
        "weekends": ["09:00-11:30", "14:30-18:00"]
    }
    if not availability_str:
        return default
    try:
        return json.loads(availability_str)
    except json.JSONDecodeError:
        return default


def calculate_age_years(birthday_str: str) -> float:
    """Calculate age in years from birthday string."""
    if not birthday_str:
        return 2.5  # Default
    try:
        birthday = datetime.strptime(birthday_str, "%Y-%m-%d").date()
        today = date.today()
        age_days = (today - birthday).days
        return round(age_days / 365.25, 1)
    except ValueError:
        return 2.5


class Config:
    """Application configuration loaded from environment variables."""

    # LLM Provider
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "anthropic")  # "anthropic" or "openai"

    # API Keys
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    EVENTBRITE_API_KEY: str = os.getenv("EVENTBRITE_API_KEY", "")
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
    GOOGLE_SEARCH_ENGINE_ID: str = os.getenv("GOOGLE_SEARCH_ENGINE_ID", "")
    TICKETMASTER_API_KEY: str = os.getenv("TICKETMASTER_API_KEY", "")

    # User Profile
    HOME_LAT: float = float(os.getenv("HOME_LAT", "37.7749"))
    HOME_LON: float = float(os.getenv("HOME_LON", "-122.4194"))
    RADIUS_MILES: float = float(os.getenv("RADIUS_MILES", "25"))
    CHILD_BIRTHDAY: str = os.getenv("CHILD_BIRTHDAY", "")

    # Deployment
    DEPLOY_HOST: str = os.getenv("DEPLOY_HOST", "")
    DEPLOY_USER: str = os.getenv("DEPLOY_USER", "root")
    DEPLOY_SSH_KEY: str = os.getenv("DEPLOY_SSH_KEY", "~/.ssh/id_rsa")

    # Database
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "data/events.db")

    # Scheduling
    DIGEST_DAY: str = os.getenv("DIGEST_DAY", "sunday")
    DIGEST_TIME: str = os.getenv("DIGEST_TIME", "08:00")
    TIMEZONE: str = os.getenv("TIMEZONE", "America/Los_Angeles")

    # LLM Models
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    @classmethod
    def get_llm_api_key(cls) -> str:
        """Get the API key for the configured LLM provider."""
        if cls.LLM_PROVIDER == "anthropic":
            return cls.ANTHROPIC_API_KEY
        return cls.OPENAI_API_KEY

    @classmethod
    def get_database_url(cls) -> str:
        """Get the SQLite database URL."""
        db_path = BASE_DIR / cls.DATABASE_PATH
        db_path.parent.mkdir(exist_ok=True)
        return f"sqlite:///{db_path}"

    @classmethod
    def validate(cls) -> list[str]:
        """Validate required configuration. Returns list of missing items."""
        missing = []

        # Check LLM API key
        if cls.LLM_PROVIDER == "anthropic" and not cls.ANTHROPIC_API_KEY:
            missing.append("ANTHROPIC_API_KEY")
        elif cls.LLM_PROVIDER == "openai" and not cls.OPENAI_API_KEY:
            missing.append("OPENAI_API_KEY")

        if not cls.TELEGRAM_BOT_TOKEN:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not cls.TELEGRAM_CHAT_ID:
            missing.append("TELEGRAM_CHAT_ID")

        return missing


# Parse availability from environment
_availability = parse_availability(os.getenv("AVAILABILITY", ""))

# Calculate child's current age
_child_age = calculate_age_years(Config.CHILD_BIRTHDAY)

# User profile for relevance scoring
USER_PROFILE = {
    "home_lat": Config.HOME_LAT,
    "home_lon": Config.HOME_LON,
    "radius_miles": Config.RADIUS_MILES,
    "availability": _availability,
    "family": {
        "child_age_years": _child_age,
        "child_birthday": Config.CHILD_BIRTHDAY,
    },
    "interests": [
        "toddler",
        "baby",
        "kids",
        "family",
        "music",
        "outdoor",
        "storytime",
        "story time",
        "markets",
        "farm",
        "animals",
        "zoo",
        "playground",
        "arts and crafts",
        "dance",
        "nature",
        "museum",
        "aquarium",
        "puppet",
        "festival",
    ],
    "avoid": [
        "21+",
        "18+",
        "adults only",
        "late evening",
        "nightclub",
        "bar crawl",
    ]
}

# Bay Area cities and regions to search
BAY_AREA_LOCATIONS = [
    {"city": "San Francisco", "lat": 37.7749, "lon": -122.4194},
    {"city": "Oakland", "lat": 37.8044, "lon": -122.2712},
    {"city": "Berkeley", "lat": 37.8716, "lon": -122.2727},
    {"city": "San Mateo", "lat": 37.5630, "lon": -122.3255},
    {"city": "Palo Alto", "lat": 37.4419, "lon": -122.1430},
    {"city": "San Jose", "lat": 37.3382, "lon": -121.8863},
    {"city": "Sausalito", "lat": 37.8591, "lon": -122.4853},
    {"city": "Mill Valley", "lat": 37.9060, "lon": -122.5449},
]

# Search queries for Google Custom Search
DISCOVERY_QUERIES = [
    "San Francisco toddler event this weekend",
    "Bay Area family festival",
    "Oakland kids event",
    "Berkeley children activities",
    "Peninsula family event",
    "SF baby music class",
    "Bay Area kids concert",
    "Bay Area farmers market family",
    "Golden Gate Park kids event",
    "San Francisco zoo event",
    "Oakland museum family day",
    "Bay Area outdoor family event",
    "SF children's theater",
    "Bay Area family show tickets",
]

# Known sources to scrape
SCRAPE_SOURCES = [
    {
        "name": "SF Public Library",
        "url": "https://sfpl.org/events",
        "type": "calendar"
    },
    {
        "name": "SF Botanical Garden",
        "url": "https://www.sfbg.org/events",
        "type": "calendar"
    },
    {
        "name": "Oakland Zoo",
        "url": "https://www.oaklandzoo.org/events",
        "type": "calendar"
    },
    {
        "name": "FunCheapSF",
        "url": "https://sf.funcheap.com/",
        "type": "listings"
    },
    {
        "name": "SF Recreation & Parks",
        "url": "https://sfrecpark.org/calendar/",
        "type": "calendar"
    },
]

# Keywords indicating events that typically sell out fast
URGENT_KEYWORDS = [
    # Event types that sell out
    "baby rave",
    "baby disco",
    "toddler disco",
    "kids concert",
    "family concert",
    "children's concert",
    "sensory friendly",
    "relaxed performance",

    # Scarcity indicators
    "limited tickets",
    "small venue",
    "sells out",
    "sold out last",
    "limited capacity",
    "intimate venue",
    "book early",
    "popular annual",
    "tickets go fast",

    # Special events
    "holiday special",
    "seasonal event",
    "annual tradition",
]

# Venues known for limited capacity / selling out
HIGH_DEMAND_VENUES = [
    # Small music venues
    "The Chapel",
    "Bottom of the Hill",
    "Rickshaw Stop",
    "Great American Music Hall",
    "The Independent",
    "Swedish American Hall",
    # Children's theaters
    "Children's Creativity Museum",
    "Bay Area Children's Theatre",
    "Zeum",
    # Small event spaces
    "ODC Theater",
    "BATS Improv",
]

# Keywords indicating tickets not yet on sale (for early alerts)
UPCOMING_TICKET_KEYWORDS = [
    "tickets on sale soon",
    "tickets available",
    "on sale date",
    "presale",
    "pre-sale",
    "coming soon",
    "announced",
    "just announced",
    "save the date",
]
