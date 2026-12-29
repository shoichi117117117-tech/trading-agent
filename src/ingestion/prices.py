"""Daily OHLCV price fetching for Japanese equities via yfinance."""

from __future__ import annotations

import logging
import math
from datetime import date, timedelta

import yfinance as yf

from src.schemas import PriceBar

logger = logging.getLogger(__name__)

DEFAULT_HISTORY_DAYS = 365


def _to_float(value: object) -> float | None:
    """Coerce a cell to float, mapping NaN/None to ``None``."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def fetch_daily_ohlcv(
    ticker: str,
    start: date | None = None,
    end: date | None = None,
) -> list[PriceBar]:
    """Fetch daily OHLCV bars for ``ticker``.

    ``start``/``end`` default to the trailing year (inclusive of today); rows
    missing any OHLC value are dropped to avoid storing corrupt bars.
    """
    today = date.today()
    start = start or today - timedelta(days=DEFAULT_HISTORY_DAYS)
    end = end or today + timedelta(days=1)

    df = yf.Ticker(ticker).history(
        start=start.isoformat(),
        end=end.isoformat(),
        auto_adjust=False,  # store raw, unadjusted prices
        actions=False,
    )
    if df is None or df.empty:
        return []

    bars: list[PriceBar] = []
    for timestamp, row in df.iterrows():
        open_, high, low, close = (
            _to_float(row.get(k)) for k in ("Open", "High", "Low", "Close")
        )
        if open_ is None or high is None or low is None or close is None:
            logger.warning(
                "Dropping incomplete bar for %s on %s", ticker, timestamp.date()
            )
            continue
        volume = _to_float(row.get("Volume"))
        bars.append(
            PriceBar(
                ticker=ticker,
                date=timestamp.date(),
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=int(volume) if volume is not None else 0,
            )
        )
    return bars
