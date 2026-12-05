"""Market quote via yfinance. Always labelled as possibly delayed."""
from __future__ import annotations

from datetime import datetime, timezone

import yfinance as yf

DELAY_LABEL = "Market data via Yahoo Finance (yfinance); may be delayed. Not for trading decisions."


def get_quote(ticker: str) -> dict:
    t = yf.Ticker(ticker)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    daily = t.history(period="7d", interval="1d", auto_adjust=False)
    if daily.empty:
        raise RuntimeError(f"No price data from yfinance for {ticker}")
    # Use the last intraday bar's own timestamp (not "now") so staleness is visible.
    intraday = t.history(period="1d", interval="1m", auto_adjust=False)
    if not intraday.empty:
        price, as_of, basis = float(intraday["Close"].iloc[-1]), intraday.index[-1], "last 1-minute bar"
    else:
        price, as_of, basis = float(daily["Close"].iloc[-1]), daily.index[-1], "daily close"
    # Previous close = last daily close strictly before the quote's trading day.
    prior = daily[daily.index.date < as_of.date()]
    prev_close = float(prior["Close"].iloc[-1]) if not prior.empty else None
    change = price - prev_close if prev_close else None
    return {
        "ticker": ticker.upper(),
        "price": round(price, 2),
        "currency": "USD",
        "previous_close": round(prev_close, 2) if prev_close else None,
        "change": round(change, 2) if change is not None else None,
        "change_pct": round(change / prev_close * 100, 2) if change is not None else None,
        "as_of": as_of.isoformat(),
        "price_basis": basis,
        "fetched_at": fetched_at,
        "label": DELAY_LABEL,
        "source_url": f"https://finance.yahoo.com/quote/{ticker.upper()}",
    }
