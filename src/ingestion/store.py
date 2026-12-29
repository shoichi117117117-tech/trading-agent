"""SQLite schema + idempotent upserts for ingested market data."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from src.schemas import PriceBar, RawNewsItem


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    """Create tables if they do not exist; safe to call on every run."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS raw_news (
            article_id   TEXT PRIMARY KEY,
            ticker       TEXT NOT NULL,
            title        TEXT NOT NULL,
            url          TEXT NOT NULL,
            source       TEXT NOT NULL DEFAULT '',
            published_at TEXT NOT NULL,
            ingested_at  TEXT NOT NULL,
            raw_text     TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS price_bars (
            ticker TEXT NOT NULL,
            date   TEXT NOT NULL,
            open   REAL NOT NULL,
            high   REAL NOT NULL,
            low    REAL NOT NULL,
            close  REAL NOT NULL,
            volume INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (ticker, date)
        );
        """
    )
    conn.commit()


def init_db(db_path: Path) -> sqlite3.Connection:
    conn = connect(db_path)
    create_schema(conn)
    return conn


def _as_utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def upsert_news_items(conn: sqlite3.Connection, items: list[RawNewsItem]) -> int:
    """Insert news items, ignoring duplicates by ``article_id``.

    Returns the number of rows actually inserted.
    """
    if not items:
        return 0
    rows = [
        (
            item.article_id,
            item.ticker,
            item.title,
            item.url,
            item.source,
            _as_utc_iso(item.published_at),
            _as_utc_iso(item.ingested_at),
            item.raw_text,
        )
        for item in items
    ]
    cursor = conn.executemany(
        "INSERT OR IGNORE INTO raw_news "
        "(article_id, ticker, title, url, source, published_at, ingested_at, raw_text) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return cursor.rowcount


def upsert_price_bars(conn: sqlite3.Connection, bars: list[PriceBar]) -> int:
    """Insert price bars, ignoring duplicates by ``(ticker, date)``.

    Returns the number of rows actually inserted.
    """
    if not bars:
        return 0
    rows = [
        (bar.ticker, bar.date.isoformat(), bar.open, bar.high, bar.low, bar.close, bar.volume)
        for bar in bars
    ]
    cursor = conn.executemany(
        "INSERT OR IGNORE INTO price_bars "
        "(ticker, date, open, high, low, close, volume) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return cursor.rowcount
