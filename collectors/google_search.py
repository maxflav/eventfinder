"""Google Custom Search event collector for broad discovery."""

import requests
from datetime import datetime, timedelta
from typing import Optional
import random

from .base import BaseCollector, CollectorResult
from config import Config, DISCOVERY_QUERIES


class GoogleSearchCollector(BaseCollector):
    """Collect event URLs via Google Custom Search API."""

    name = "google_search"
    source_type = "search"

    BASE_URL = "https://www.googleapis.com/customsearch/v1"

    def __init__(self):
        super().__init__()
        self.api_key = Config.GOOGLE_API_KEY
        self.search_engine_id = Config.GOOGLE_SEARCH_ENGINE_ID

    def collect(self) -> CollectorResult:
        """Search for family events and return URLs for LLM extraction."""
        if not self.api_key or not self.search_engine_id:
            return CollectorResult(
                source=self.name,
                success=False,
                error_message="Google API key or Search Engine ID not configured"
            )

        all_results = []

        # Rotate through queries (pick 3-4 per run to stay within quotas)
        queries = random.sample(DISCOVERY_QUERIES, min(4, len(DISCOVERY_QUERIES)))

        for query in queries:
            try:
                results = self._search(query)
                all_results.extend(results)
            except Exception as e:
                self.logger.error(f"Error searching '{query}': {e}")

        return CollectorResult(
            source=self.name,
            events=all_results,  # These are search results, not normalized events
            success=True
        )

    def _search(self, query: str) -> list[dict]:
        """Execute a search query."""
        params = {
            "key": self.api_key,
            "cx": self.search_engine_id,
            "q": query,
            "num": 10,
            "dateRestrict": "m1",  # Last month
        }

        results = []

        try:
            response = requests.get(self.BASE_URL, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()

            for item in data.get("items", []):
                results.append({
                    "title": item.get("title", ""),
                    "url": item.get("link", ""),
                    "snippet": item.get("snippet", ""),
                    "source": self.name,
                    "query": query,
                    "needs_extraction": True,  # Flag for LLM extraction
                })

        except requests.RequestException as e:
            self.logger.error(f"Google Search API error: {e}")

        return results


class WebContentExtractor:
    """Extract event information from web pages using requests + basic parsing."""

    def __init__(self):
        self.logger = __import__("logging").getLogger("web_extractor")

    def fetch_page_content(self, url: str) -> Optional[str]:
        """Fetch and extract text content from a URL."""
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
            for element in soup(["script", "style", "nav", "footer", "header"]):
                element.decompose()

            # Convert to markdown-ish text
            h = html2text.HTML2Text()
            h.ignore_links = False
            h.ignore_images = True
            text = h.handle(str(soup))

            # Limit length
            return text[:15000]

        except Exception as e:
            self.logger.error(f"Error fetching {url}: {e}")
            return None
