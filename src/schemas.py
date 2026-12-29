"""Pydantic v2 data contracts for the ingestion layer."""

from __future__ import annotations

from datetime import UTC, date, datetime

from pydantic import BaseModel, Field, field_validator


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` normalized to a timezone-aware UTC datetime.

    Naive datetimes are assumed to already be UTC; aware datetimes are
    converted to UTC. Keeps ``published_at``/``ingested_at`` strictly
    separated and comparable, which prevents look-ahead bias.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PriceBar(BaseModel):
    """Daily OHLCV bar for a single ticker."""

    ticker: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int = 0


class RawNewsItem(BaseModel):
    """Raw, unmodified news item as ingested by the pipeline."""

    article_id: str = Field(min_length=1)
    ticker: str
    title: str = Field(min_length=1)
    url: str = Field(min_length=1)
    source: str = ""
    published_at: datetime
    ingested_at: datetime
    raw_text: str = ""

    @field_validator("published_at", "ingested_at")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)
