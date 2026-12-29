"""Japanese news ingestion via Google News RSS (feedparser).

The Google News RSS only exposes headline, link, publisher and publish time,
so ``raw_text`` is the cleaned headline (there is no article body to fetch).
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime
from html import unescape
from urllib.parse import urlencode

import feedparser

from src.schemas import RawNewsItem

logger = logging.getLogger(__name__)

GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
RSS_QUERY_PARAMS = {"hl": "ja", "gl": "JP", "ceid": "JP:ja"}


def make_article_id(url: str, title: str) -> str:
    """Deterministic SHA-256 hash of ``url + title`` for deduplication."""
    return hashlib.sha256(f"{url}{title}".encode()).hexdigest()


def build_feed_url(query: str) -> str:
    """Build the Google News RSS URL for a Japanese query."""
    params = {"q": query, **RSS_QUERY_PARAMS}
    return f"{GOOGLE_NEWS_RSS_URL}?{urlencode(params)}"


def clean_text(text: str) -> str:
    """Strip HTML tags and unescape entities (titles arrive as HTML)."""
    text = re.sub(r"<[^>]+>", "", text)
    return unescape(text).strip()


def fetch_news(query: str, ticker: str, limit: int = 30) -> list[RawNewsItem]:
    """Fetch Japanese news headlines for ``query`` from Google News RSS.

    ``published_at`` comes from the feed (UTC); ``ingested_at`` is the time
    this process fetched the item. Both are enforced to UTC by the schema.
    Parse failures return an empty list instead of raising.
    """
    url = build_feed_url(query)
    logger.debug("Fetching news feed: %s", url)
    try:
        feed = feedparser.parse(url)
    except Exception:
        logger.exception("Failed to parse Google News feed: %s", url)
        return []

    items: list[RawNewsItem] = []
    for entry in feed.get("entries", [])[:limit]:
        title = clean_text(entry.get("title", ""))
        link = str(entry.get("link", ""))
        if not title or not link:
            continue

        source = (entry.get("source") or {}).get("title", "")
        published = entry.get("published_parsed")
        if published is not None:
            published_at = datetime(*published[:6], tzinfo=UTC)
        else:
            logger.warning(
                "No publish time for %s; defaulting to ingest time", link
            )
            published_at = datetime.now(UTC)

        items.append(
            RawNewsItem(
                article_id=make_article_id(link, title),
                ticker=ticker,
                title=title,
                url=link,
                source=source,
                published_at=published_at,
                ingested_at=datetime.now(UTC),
                raw_text=title,
            )
        )
    return items
