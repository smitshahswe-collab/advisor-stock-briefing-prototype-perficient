"""Minimal SEC EDGAR client: polite User-Agent, rate limit, on-disk cache."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import requests

# SEC asks automated clients to identify themselves. Override via env.
USER_AGENT = os.getenv("SEC_USER_AGENT", "AdvisorStockBriefing/0.1 demo@example.com")
CACHE_DIR = Path(os.getenv("BRIEFING_CACHE_DIR", ".cache"))
CACHE_TTL_S = 6 * 3600  # filings/facts change at most a few times a day
_MIN_INTERVAL_S = 0.15  # SEC limit is 10 req/s; stay well under
_last_call = 0.0


class SecError(RuntimeError):
    pass


class UnknownTickerError(SecError):
    pass


class NotFoundError(SecError):
    pass


def _get(url: str, *, as_json: bool):
    global _last_call
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    path = CACHE_DIR / key
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_S:
        raw = path.read_text()
    else:
        wait = _MIN_INTERVAL_S - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        _last_call = time.time()
        if r.status_code == 404:
            raise NotFoundError(f"SEC returned 404 for {url}")
        if r.status_code != 200:
            raise SecError(f"SEC returned {r.status_code} for {url}")
        raw = r.text
        CACHE_DIR.mkdir(exist_ok=True)
        path.write_text(raw)
    return json.loads(raw) if as_json else raw


def get_json(url: str) -> dict:
    return _get(url, as_json=True)


def get_text(url: str) -> str:
    return _get(url, as_json=False)


TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


def resolve_ticker(ticker: str) -> dict:
    """Return {'ticker', 'cik' (10-digit str), 'name'}; raises if unknown."""
    t = ticker.strip().upper().replace(".", "-")  # SEC uses BRK-B style
    for row in get_json(TICKERS_URL).values():
        if row["ticker"].upper() == t:
            return {"ticker": t, "cik": f"{int(row['cik_str']):010d}", "name": row["title"],
                    "source_url": TICKERS_URL}
    raise UnknownTickerError(f"Ticker {ticker!r} not found in SEC company_tickers.json (US-listed SEC filers only)")
