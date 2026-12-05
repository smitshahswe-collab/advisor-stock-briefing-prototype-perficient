#!/usr/bin/env bash
# Advisor Stock Briefing: one-shot setup + start.
#   ./run.sh                 setup (if needed) and start on http://localhost:8000
#   PORT=8080 ./run.sh       different port
#   ./run.sh --setup-only    create venv + install deps, don't start
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
VENV="${VENV:-.venv}"

# 1. Python 3.12 virtual env (uv if available, else python3.12 -m venv)
if [ ! -x "$VENV/bin/python" ]; then
  echo "==> Creating virtual env in $VENV (Python 3.12)"
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 "$VENV"
  elif command -v python3.12 >/dev/null 2>&1; then
    python3.12 -m venv "$VENV"
  else
    echo "!! Python 3.12 not found. Install it:  brew install python@3.12   (or install uv)"; exit 1
  fi
fi

# 2. Dependencies
echo "==> Installing dependencies"
if command -v uv >/dev/null 2>&1; then
  uv pip install --quiet --python "$VENV/bin/python" -r requirements.txt
else
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  "$VENV/bin/python" -m pip install --quiet -r requirements.txt
fi

# 3. API key (.env). Never printed.
[ -f .env ] || { cp .env.example .env; echo "==> Created .env from .env.example"; }
if ! grep -Eq '^(GEMINI_API_KEY|GOOGLE_API_KEY)=.+' .env && [ -z "${GEMINI_API_KEY:-}${GOOGLE_API_KEY:-}" ]; then
  echo "!! No Gemini key in .env: add GEMINI_API_KEY=... (financials still work; AI summary + LLM verifier are skipped)"
fi

[ "${1:-}" = "--setup-only" ] && { echo "==> Setup done"; exit 0; }

# 4. Start
echo "==> Starting on http://localhost:$PORT   (try ticker AAPL; Ctrl+C to stop)"
( sleep 2 && open "http://localhost:$PORT" >/dev/null 2>&1 || true ) &
exec "$VENV/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$PORT"
