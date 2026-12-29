"""Unit tests for the Week 1 ingestion MVP (mocked data, no live network)."""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime

import pandas as pd
import pytest

from src.ingestion import news as news_mod
from src.ingestion import prices as prices_mod
from src.ingestion import run as run_mod
from src.ingestion.news import build_feed_url, make_article_id
from src.ingestion.store import init_db, upsert_news_items
from src.schemas import PriceBar, RawNewsItem


def _news_item(url: str, title: str, ticker: str = "7203.T") -> RawNewsItem:
    return RawNewsItem(
        article_id=make_article_id(url, title),
        ticker=ticker,
        title=title,
        url=url,
        source="Google News",
        published_at=datetime(2026, 12, 28, 3, 30, tzinfo=UTC),
        ingested_at=datetime(2026, 12, 28, 4, 0, tzinfo=UTC),
    )


# --- Test 1: deterministic hashing + 0 duplicates on the second run ---------

def test_article_id_deterministic_and_dedup_second_run_inserts_zero(tmp_path):
    url, title = "https://example.com/news/toyota", "トヨタ自動車、新車を発表"

    assert make_article_id(url, title) == make_article_id(url, title)
    assert make_article_id(url, title) != make_article_id(url, title + " 改訂版")
    assert len(make_article_id(url, title)) == 64  # sha256 hexdigest

    item = _news_item(url, title)
    conn = init_db(tmp_path / "dedup.db")
    try:
        assert upsert_news_items(conn, [item]) == 1
        # Second identical run inserts 0 duplicate rows.
        assert upsert_news_items(conn, [item]) == 0
        # Duplicates inside a single batch are also collapsed.
        assert upsert_news_items(conn, [item, item]) == 0
    finally:
        conn.close()


def test_batch_is_idempotent_across_runs(tmp_path, monkeypatch):
    """Running ingest_tickers twice with identical data inserts 0 duplicates."""

    def fake_prices(ticker: str) -> list[PriceBar]:
        return [
            PriceBar(
                ticker=ticker,
                date=date(2026, 12, 28),
                open=1.0,
                high=2.0,
                low=0.5,
                close=1.5,
                volume=100,
            )
        ]

    def fake_news(query: str, ticker: str) -> list[RawNewsItem]:
        return [
            _news_item("https://example.com/x", f"{query}-title", ticker=ticker)
        ]

    monkeypatch.setattr(run_mod, "fetch_daily_ohlcv", fake_prices)
    monkeypatch.setattr(run_mod, "fetch_news", fake_news)

    tickers = [
        {
            "ticker": "7203.T",
            "name": "Toyota Motor",
            "search_queries": ["7203", "トヨタ自動車"],
        }
    ]
    db = tmp_path / "market_data.db"
    first = run_mod.ingest_tickers(tickers, db)
    second = run_mod.ingest_tickers(tickers, db)

    # First run inserts 1 price bar and 2 distinct news items (one per query).
    assert first == {"7203.T": {"news": 2, "prices": 1}}
    # Second run: 0 duplicates everywhere.
    assert second == {"7203.T": {"news": 0, "prices": 0}}


# --- Test 2: naive / non-UTC timestamps are normalized to UTC ---------------

def test_naive_and_non_utc_timestamps_are_normalized_to_utc():
    item = RawNewsItem(
        article_id="abc123",
        ticker="7203.T",
        title="トヨタ自動車、決算発表",
        url="https://example.com/a",
        source="日経",
        published_at="2026-12-28 03:30:00",  # naive -> treated as UTC
        ingested_at="2026-12-28T09:00:00+09:00",  # JST -> 2026-12-28 00:00 UTC
    )
    assert item.published_at == datetime(2026, 12, 28, 3, 30, tzinfo=UTC)
    assert item.ingested_at == datetime(2026, 12, 28, 0, 0, tzinfo=UTC)
    assert item.published_at.utcoffset() == UTC.utcoffset(None)
    assert item.ingested_at.utcoffset() == UTC.utcoffset(None)
    # published_at must stay strictly separate from ingested_at.
    assert item.published_at != item.ingested_at


def test_fetch_news_parses_entry_and_enforces_utc(monkeypatch):
    def fake_parse(url: str, **kwargs):
        return {
            "entries": [
                {
                    "title": "<b>トヨタ</b>&amp;ホンダ、提携を検討",
                    "link": "https://example.com/toyota-honda",
                    "published_parsed": time.struct_time(
                        (2026, 12, 28, 3, 30, 0, 0, 362, 0)
                    ),
                    "source": {"title": "日本経済新聞"},
                },
                {
                    "title": "見出し（日時なし）",
                    "link": "https://example.com/no-time",
                },
            ]
        }

    monkeypatch.setattr(news_mod.feedparser, "parse", fake_parse)
    items = news_mod.fetch_news("トヨタ自動車", ticker="7203.T")

    assert len(items) == 2
    first, second = items
    assert first.title == "トヨタ&ホンダ、提携を検討"
    assert first.source == "日本経済新聞"
    assert first.ticker == "7203.T"
    assert first.url == "https://example.com/toyota-honda"
    assert first.article_id == make_article_id(first.url, first.title)
    assert first.published_at == datetime(2026, 12, 28, 3, 30, tzinfo=UTC)
    assert first.published_at.utcoffset() == UTC.utcoffset(None)
    assert first.ingested_at.utcoffset() == UTC.utcoffset(None)
    # Item without a publish time still gets a UTC-validated timestamp.
    assert second.published_at.utcoffset() == UTC.utcoffset(None)


def test_build_feed_url_uses_japanese_params():
    url = build_feed_url("トヨタ自動車")
    assert url.startswith("https://news.google.com/rss/search?")
    assert "q=" in url
    assert "hl=ja" in url
    assert "gl=JP" in url
    assert "ceid=JP%3Aja" in url


# --- Price mapping (mocked yfinance) ------------------------------------------

def test_fetch_daily_ohlcv_maps_rows_and_drops_nan(monkeypatch):
    class FakeTicker:
        def __init__(self, symbol: str):
            self.symbol = symbol

        def history(self, **kwargs):
            index = pd.to_datetime(["2026-12-26", "2026-12-29"]).tz_localize(
                "Asia/Tokyo"
            )
            return pd.DataFrame(
                {
                    "Open": [10.0, 9.5],
                    "High": [11.0, 10.0],
                    "Low": [9.8, 9.2],
                    "Close": [10.8, float("nan")],
                    "Volume": [1_000_000, 2_000_000],
                },
                index=index,
            )

    monkeypatch.setattr(prices_mod.yf, "Ticker", FakeTicker)
    bars = prices_mod.fetch_daily_ohlcv("7203.T")

    assert [bar.ticker for bar in bars] == ["7203.T"]
    assert bars[0].date == date(2026, 12, 26)
    assert bars[0].close == pytest.approx(10.8)
    assert bars[0].volume == 1_000_000
    assert len(bars) == 1  # row with NaN close is dropped


# --- Test 3: one failing ticker/feed must not crash the batch ----------------

def test_batch_continues_on_fetch_errors(tmp_path, monkeypatch, caplog):
    def fake_prices(ticker: str) -> list[PriceBar]:
        if ticker == "7203.T":
            raise ConnectionError("mock network down")
        return [
            PriceBar(
                ticker=ticker,
                date=date(2026, 12, 28),
                open=1.0,
                high=2.0,
                low=0.5,
                close=1.5,
                volume=100,
            )
        ]

    def fake_news(query: str, ticker: str) -> list[RawNewsItem]:
        if query == "7203":
            raise ConnectionError("mock feed down")
        return [_news_item("https://example.com/b", f"{ticker}-n", ticker=ticker)]

    monkeypatch.setattr(run_mod, "fetch_daily_ohlcv", fake_prices)
    monkeypatch.setattr(run_mod, "fetch_news", fake_news)

    tickers = [
        {
            "ticker": "7203.T",
            "name": "Toyota Motor",
            "search_queries": ["7203", "トヨタ自動車"],
        },
        {"ticker": "6758.T", "name": "Sony Group", "search_queries": ["6758"]},
    ]
    db = tmp_path / "tolerant.db"

    with caplog.at_level(logging.ERROR):
        summary = run_mod.ingest_tickers(tickers, db)

    # Error was logged and the batch finished without crashing.
    assert "mock feed down" in caplog.text
    assert "mock network down" in caplog.text

    # Broken ticker: price fetch failed, but its second news query still landed.
    assert summary["7203.T"] == {"news": 1, "prices": 0}
    # Healthy ticker fully ingested.
    assert summary["6758.T"] == {"news": 1, "prices": 1}

    rows = init_db(db).execute(
        "SELECT COUNT(*) FROM raw_news WHERE ticker = '6758.T'"
    ).fetchone()
    assert rows[0] == 1
