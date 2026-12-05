# Advisor Stock Briefing

Enter a US ticker, get a **cited briefing** for a wealth advisor: delayed quote, revenue / net income / diluted EPS
with year-over-year changes, and AI-summarized risks and MD&A from the latest 10-K/10-Q. Every claim carries an
exact source quote and link, and is labelled **Verified** or **Needs review**. No buy/sell/hold advice.

```
ticker -> SEC CIK -> yfinance quote (may be delayed)
                  -> EDGAR latest 10-K/10-Q -> Risk Factors, MD&A text
                  -> XBRL companyfacts -> period-matched metrics, changes computed in code
       -> Gemini summary (JSON, exact quotes) -> no-advice guardrail
       -> verifier: code checks quotes + numbers, 2nd Gemini call checks support -> Verified / Needs review
       -> FastAPI JSON (app/schema.py) -> React UI (static/)
```

## Prerequisites

- macOS (tested on macOS, Apple Silicon)
- **Python 3.12** — `brew install python@3.12`, or [uv](https://docs.astral.sh/uv/) (`brew install uv`), which can fetch 3.12 itself
- Internet access: SEC EDGAR, Yahoo Finance, Gemini API, and esm.sh (the UI loads React from a CDN)
- A **Gemini API key** from https://aistudio.google.com/apikey. Without one, the financials still work, but the AI
  summary and the LLM verifier are skipped and every claim shows *Needs review*.

## Quick start (one command)

```bash
cd "/path/to/Advisor Stock Briefing"
./run.sh
```

`run.sh` creates `.venv` (Python 3.12), installs `requirements.txt`, creates `.env` from `.env.example` if missing,
starts the server, and opens the browser. Put your key in `.env` (`GEMINI_API_KEY=...`) and re-run.

## Manual setup (copy/paste)

```bash
cd "/path/to/Advisor Stock Briefing"

# 1. virtual env (pick one)
python3.12 -m venv .venv                 # plain Python
# uv venv --python 3.12 .venv            # or with uv

# 2. dependencies
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
# (uv: uv pip install --python .venv/bin/python -r requirements.txt)

# 3. API key
cp .env.example .env
open -e .env                             # set GEMINI_API_KEY=...  (GOOGLE_API_KEY also works)

# 4. start
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Use it

- Open **http://localhost:8000** and enter **`AAPL`** (also try `MSFT`, `JPM`). A first request takes ~10–20 s
  (SEC downloads + two LLM calls); repeats within 10 minutes are cached.
- No backend / offline demo of the UI: **http://localhost:8000/?demo=1** renders `static/sample_briefing.json`.
- API directly:
  ```bash
  curl -s http://localhost:8000/api/health
  curl -s http://localhost:8000/api/briefing/AAPL | python3 -m json.tool | head -50
  ```
- Data layer only (no LLM, prints the period-matched numbers and extracted sections):
  ```bash
  .venv/bin/python -m app.data AAPL
  ```

## Tests and evaluation

```bash
# Offline unit/integration tests (no network, fake LLMs) - number matching, quote verification,
# no-advice guardrail, missing data, API errors
.venv/bin/python -m pytest -q tests

# Optional live end-to-end test (real SEC + Gemini)
RUN_LIVE=1 .venv/bin/python -m pytest -q tests/test_live.py

# Live eval: runs real briefings and scores verified rate, quote/number failures, guardrail, missing data
.venv/bin/python scripts/eval.py AAPL MSFT JPM      # writes out/eval_<timestamp>.json

# Environment check (Gemini key, model access)
.venv/bin/python scripts/check_env.py
```

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | — | Gemini key. Never printed or logged. |
| `GEMINI_CHAT_MODEL` | `gemini-3.5-flash` | Summary model |
| `GEMINI_VERIFIER_MODEL` | = chat model | Second-opinion verifier model |
| `SEC_USER_AGENT` | generic demo string | SEC asks for `AppName contact@domain` |
| `PORT` (run.sh only) | `8000` | Server port |

## Project layout

| Path | What |
|---|---|
| `app/schema.py` | API response contract (Pydantic). Sample: `contracts/sample_briefing.json` |
| `app/sec.py`, `quote.py`, `filings.py`, `financials.py`, `data.py` | Data layer: ticker→CIK, quote, filing sections, XBRL metrics |
| `app/llm.py`, `pipeline.py`, `verify.py`, `guardrail.py` | Gemini calls, briefing assembly, verifier, no-advice guardrail |
| `app/main.py` | FastAPI server (API + serves the UI) |
| `static/` | React UI (no build step) |
| `tests/` | pytest suite; `scripts/eval.py` live eval |
| `CONTRACTS.md` | Interfaces and verification rules |

## Troubleshooting

- **Every claim says "Needs review" / "Verifier LLM unavailable"** — usually the Gemini free-tier daily quota
  (≈20 requests/day per model; each briefing uses 2). Quota is per model, so switch models without editing `.env`:
  ```bash
  GEMINI_CHAT_MODEL=gemini-3.1-flash-lite ./run.sh
  ```
- **`permission denied: ./run.sh`** — `chmod +x run.sh`
- **Blank page** — the UI loads React from esm.sh; check internet access, or try `/?demo=1`.
- **Port in use** — `PORT=8080 ./run.sh`

## Known limitations

- Section extraction is heading-based; unusual filing layouts can miss a section (reported under *Missing data*).
- The quote is labelled *may be delayed*; it is not suitable for trading decisions.
- Long sections are capped before the LLM sees them, so the summary may not cover the end of a long Risk Factors section.
- Informational only — not investment advice.
