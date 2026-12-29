"""Batch ingestion runner: fetches prices + Japanese news for all tickers."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from src.ingestion.news import fetch_news
from src.ingestion.prices import fetch_daily_ohlcv
from src.ingestion.store import init_db, upsert_news_items, upsert_price_bars

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = Path("config/tickers.yaml")
DEFAULT_DB = Path("data/market_data.db")


def load_tickers(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    tickers = data.get("tickers")
    if not isinstance(tickers, list) or not tickers:
        raise ValueError(f"No tickers found in {path}")
    return tickers


def _ingest_news(conn, ticker: str, queries: Sequence[str]) -> int:
    total = 0
    for query in queries:
        try:
            items = fetch_news(query, ticker)
        except Exception:
            logger.exception(
                "News fetch failed for %s (query=%s); continuing", ticker, query
            )
            continue
        total += upsert_news_items(conn, items)
    return total


def _ingest_prices(conn, ticker: str) -> int:
    try:
        bars = fetch_daily_ohlcv(ticker)
    except Exception:
        logger.exception("Price fetch failed for %s; continuing", ticker)
        return 0
    return upsert_price_bars(conn, bars)


def ingest_tickers(
    tickers: list[dict[str, Any]], db_path: Path
) -> dict[str, dict[str, int]]:
    """Run the batch for every ticker.

    Failures on any ticker or feed are logged and never abort the run, so a
    single upstream error cannot crash the whole batch.
    """
    conn = init_db(db_path)
    summary: dict[str, dict[str, int]] = {}
    try:
        for config in tickers:
            ticker = str(config.get("ticker", ""))
            counts = {"news": 0, "prices": 0}
            summary[ticker] = counts
            try:
                counts["news"] = _ingest_news(
                    conn, ticker, config.get("search_queries", [])
                )
                counts["prices"] = _ingest_prices(conn, ticker)
                logger.info(
                    "Ingested %s: %d news, %d price bars",
                    ticker,
                    counts["news"],
                    counts["prices"],
                )
            except Exception:
                logger.exception(
                    "Ingestion failed for ticker %s; continuing", ticker
                )
    finally:
        conn.close()
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Daily ticker ingestion (prices + Japanese news) into SQLite."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Path to the tickers YAML file",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help="Path to the SQLite database",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        tickers = load_tickers(args.config)
    except Exception:
        logger.exception("Failed to load ticker config from %s", args.config)
        return 1

    summary = ingest_tickers(tickers, args.db)
    logger.info("Ingestion batch finished: %s", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
