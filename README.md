# Advisor Stock Briefing

Enter a US ticker, get a **cited briefing** for a wealth advisor: delayed quote, revenue / net income / diluted EPS
with year-over-year changes, and AI-summarized risks and MD&A from the latest 10-K/10-Q. Every claim carries an
exact source quote and link, and is labelled **Verified** or **Needs review**. No buy/sell/hold advice.

### 🔗 Live demo: https://advisor-stock-briefing.onrender.com

Try `AAPL`, `MSFT` or `JPM`. Hosted on Render's free plan: if nobody has visited for ~15 min, the first load takes
~30–60 s while it wakes up. A new ticker takes ~10–70 s; repeat visits within 10 min are instant. The demo allows
9 AI briefings per day (free Gemini quota); after that it still shows SEC-computed figures.

**Pitch deck:** [docs/demo__deck.pdf](docs/demo__deck.pdf) · **Results (eval + 50-company UI test):** [docs/RESULTS.md](docs/RESULTS.md)

## Demo

![Demo: AAPL briefing](docs/screenshots/demo.gif)

20-second walkthrough ([MP4](docs/screenshots/demo.mp4)): type a ticker, get the briefing, open a claim's sources, filter
to *Needs review*. The briefing was pre-loaded from the server cache; a cold run takes ~10–70 s.

## Screenshots

**Home**

![Home](docs/screenshots/01_home.png)

**Briefing overview**: quote, key metrics, claim verification, period-matched financials

![Briefing overview](docs/screenshots/02_briefing_top.png)

**Cited, verified claims**: every claim shows its checks and source quotes

![Cited claims](docs/screenshots/03_cited_claims.png)

**Needs-review filter**: claims the verifier could not fully confirm

![Needs review](docs/screenshots/04_needs_review.png)

**Edge case**: ETF (SPY) with no XBRL financials, explained instead of guessed

![ETF edge case](docs/screenshots/06_edge_case_etf.png)

**Mobile** (390 px)

<img src="docs/screenshots/05_mobile.png" alt="Mobile view" width="320">

## How it works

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
| `PORT` | `8000` | Server port |
| `AI_BRIEFINGS_PER_DAY` | unset (no cap) | Max AI briefings per day for a public demo; after that, computed SEC figures only |

## Deploy for free (Render)

The live demo above runs this way. The repo includes a `Dockerfile` and `render.yaml`. The Gemini key is entered in Render as a secret: it is never
in git or in the image, and visitors never see it.

1. Sign in at https://render.com with GitHub (free plan; no card needed).
2. **New → Blueprint** → pick this repo → Render reads `render.yaml`.
3. Paste your `GEMINI_API_KEY` (and a `SEC_USER_AGENT` like `AdvisorStockBriefing you@example.com`) → **Apply**.
4. After the build (~3–5 min) you get a URL like `https://advisor-stock-briefing.onrender.com`.

Notes: free instances sleep after ~15 min idle (first visit then takes ~30–60 s). `AI_BRIEFINGS_PER_DAY=9` keeps
visitors within the free Gemini quota; after the cap the app still serves SEC-computed figures. The same image runs
on Hugging Face Spaces (Docker, set `PORT=7860`), Google Cloud Run, or Koyeb.

> Never commit `.env` or paste the key into code. If you clone this repo, use your own free key from
> https://aistudio.google.com/apikey.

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

- US-GAAP 10-K/10-Q filers only: foreign filers (20-F, IFRS), funds and ETFs show no financials, with the reason.
- Section extraction is heading-based; unusual filing layouts can miss a section (reported under *Missing data*).
- The quote is labelled *may be delayed*; it is not suitable for trading decisions.
- Long sections are capped before the LLM sees them, so the summary may not cover the end of a long Risk Factors section.
- Informational only — not investment advice.
