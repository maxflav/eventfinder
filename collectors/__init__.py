"""Event collectors for various sources."""

from .base import BaseCollector, CollectorResult
from .eventbrite import EventbriteCollector
from .google_search import GoogleSearchCollector
from .web_scraper import WebScraperCollector
from .ticketmaster import TicketmasterCollector

__all__ = [
    "BaseCollector",
    "CollectorResult",
    "EventbriteCollector",
    "GoogleSearchCollector",
    "WebScraperCollector",
    "TicketmasterCollector",
]
