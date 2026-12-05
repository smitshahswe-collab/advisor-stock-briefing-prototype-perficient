"""Live evaluation: run real briefings for a few tickers and score the verification pipeline.

Usage:  .venv/bin/python scripts/eval.py [TICKER ...]      (default: AAPL MSFT JPM)
Writes: out/eval_<timestamp>.json

Metrics per ticker: latency, claims, verified rate, quote-check failures, number-check failures,
LLM-check verdicts, guardrail blocks, missing-data items, and an advice-language scan of the output.
Needs network (SEC, Yahoo) and a Gemini key for the LLM steps.
"""
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.guardrail import contains_advice  # noqa: E402
from app.pipeline import build_briefing  # noqa: E402


def score(ticker: str) -> dict:
    t = time.time()
    try:
        r = build_briefing(ticker)
    except Exception as e:
        return {"ticker": ticker, "error": f"{type(e).__name__}: {e}"}
    claims = r.claims
    llm = Counter(c.verification.llm_check for c in claims)
    return {
        "ticker": ticker,
        "seconds": round(time.time() - t, 1),
        "claims": len(claims),
        "llm_claims": sum(c.origin == "llm" for c in claims),
        "verified": r.verification_summary.verified,
        "verified_rate": round(r.verification_summary.verified / len(claims), 2) if claims else None,
        "quote_fail": sum(c.verification.quote_check == "fail" for c in claims),
        "number_fail": sum(c.verification.number_check == "fail" for c in claims),
        "llm_check": dict(llm),
        "guardrail_blocked": r.guardrail.blocked_claims,
        "advice_in_output": sum(contains_advice(c.text) for c in claims),
        "missing_data": [m.field for m in r.missing_data],
        "models": r.models.model_dump(),
        "needs_review": [{"id": c.id, "text": c.text, "notes": c.verification.notes}
                         for c in claims if c.verification.status == "needs_review"],
    }


if __name__ == "__main__":
    tickers = sys.argv[1:] or ["AAPL", "MSFT", "JPM"]
    results = [score(t) for t in tickers]
    cols = ["ticker", "seconds", "claims", "verified", "verified_rate", "quote_fail", "number_fail",
            "guardrail_blocked", "advice_in_output"]
    print(" | ".join(f"{c:>13}" for c in cols))
    for r in results:
        if "error" in r:
            print(f"{r['ticker']:>13} | ERROR {r['error']}")
        else:
            print(" | ".join(f"{str(r[c]):>13}" for c in cols), "| missing:", ", ".join(r["missing_data"]) or "-")
    Path("out").mkdir(exist_ok=True)
    out = Path(f"out/eval_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    out.write_text(json.dumps(results, indent=2))
    print(f"\nDetails (incl. needs-review claims and reasons): {out}")
    ok = all("error" not in r and r["quote_fail"] == 0 and r["advice_in_output"] == 0 for r in results)
    sys.exit(0 if ok else 1)
