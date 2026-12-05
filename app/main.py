"""FastAPI app. Run: .venv/bin/uvicorn app.main:app --port 8000"""
from __future__ import annotations

import os
import re
import time
from datetime import date
from pathlib import Path

import requests
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .pipeline import build_briefing
from .schema import BriefingResponse, ErrorDetail, ErrorResponse
from .sec import SecError, UnknownTickerError

STATIC = Path(__file__).resolve().parents[1] / "static"
TICKER_RE = re.compile(r"^[A-Za-z]{1,5}([.-][A-Za-z]{1,2})?$")
CACHE_TTL_S = 600
_cache: dict[str, tuple[float, BriefingResponse]] = {}
# Optional cap on AI-generated briefings per day (protects a free-tier key on a public demo). 0/unset = no cap.
# Once reached, briefings are still served with computed SEC figures only.
AI_BRIEFINGS_PER_DAY = int(os.getenv("AI_BRIEFINGS_PER_DAY") or 0)
_ai_used: dict[str, int] = {}


def _take_ai_slot() -> bool:
    if AI_BRIEFINGS_PER_DAY <= 0:
        return True
    today = date.today().isoformat()
    if _ai_used.get(today, 0) >= AI_BRIEFINGS_PER_DAY:
        return False
    if today not in _ai_used:
        _ai_used.clear()  # keep only today's counter
    _ai_used[today] = _ai_used.get(today, 0) + 1
    return True

app = FastAPI(title="Advisor Stock Briefing")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(ErrorResponse(error=ErrorDetail(code=code, message=message)).model_dump(), status_code=status)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/briefing/{ticker}", response_model=BriefingResponse, responses={
    k: {"model": ErrorResponse} for k in (400, 404, 500, 502)})
async def briefing(ticker: str):
    if not TICKER_RE.match(ticker):
        return _error(400, "invalid_ticker", "Ticker must be 1-5 letters, optionally with a class suffix like BRK-B.")
    key = ticker.upper().replace(".", "-")
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL_S:
        return hit[1]
    try:
        use_llm = _take_ai_slot()
        result = await run_in_threadpool(
            lambda: build_briefing(key, use_llm=use_llm, no_llm_reason=None if use_llm else
                                   "Daily AI limit for this demo reached; only computed financial claims are shown."))
    except SecError as e:
        if isinstance(e, UnknownTickerError) or "not found in SEC company_tickers" in str(e):
            return _error(404, "unknown_ticker", f"{key} is not a US-listed SEC filer.")
        return _error(502, "upstream_error", "SEC EDGAR returned an error. Try again shortly.")
    except requests.RequestException:
        return _error(502, "upstream_error", "Could not reach an upstream data provider. Try again shortly.")
    except Exception:
        return _error(500, "internal_error", "Unexpected error building the briefing.")
    _cache[key] = (time.time(), result)
    return result


@app.get("/")
def index():
    page = STATIC / "index.html"
    if page.exists():
        return FileResponse(page)
    return _error(404, "internal_error", "Frontend not built yet.")


if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
