"""Data layer entry point: ticker -> SourceBundle (everything the LLM may cite, each with an id and URL).

Usage: python -m app.data AAPL
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import filings, financials, quote, sec


def build_bundle(ticker: str) -> dict:
    company = sec.resolve_ticker(ticker)
    bundle: dict = {
        "company": company,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "errors": [],
        "quote": None,
        "financials": None,
        "documents": [],  # citable text sources: {"id", "form", "section", "url", "text", ...}
    }
    try:
        bundle["quote"] = quote.get_quote(company["ticker"])
    except Exception as e:  # quote is nice-to-have; SEC data is the core
        bundle["errors"].append(f"quote: {e}")
    bundle["financials"] = financials.get_financials(company["cik"])
    for f in filings.latest_filings(company["cik"]):
        for section, s in filings.load_sections(f).items():
            bundle["documents"].append({
                "id": f"{f['form']}:{section}",
                "form": f["form"], "section": section, "url": f["url"],
                "filing_date": f["filing_date"], "period_of_report": f["period_of_report"],
                "accession": f["accession"], **s,
            })
        if not any(d["accession"] == f["accession"] for d in bundle["documents"]):
            bundle["errors"].append(f"{f['form']} {f['accession']}: no sections extracted")
    return bundle


def _fmt(v: float, unit: str) -> str:
    return f"${v:,.2f}" if unit == "USD/shares" else f"${v / 1e9:,.2f}B"


def summarize(b: dict) -> str:
    c, q = b["company"], b["quote"]
    lines = [f"{c['name']} ({c['ticker']})  CIK {c['cik']}"]
    if q:
        lines.append(f"Quote: ${q['price']} ({q['change_pct']:+.2f}%) as of {q['as_of']} [{q['price_basis']}] - {q['label']}")
    for m, kinds in b["financials"]["metrics"].items():
        for kind, x in kinds.items():
            cur, pr = x["current"], x["prior_year"]
            prior = f"vs {_fmt(pr['value'], x['unit'])} ({pr['start']}..{pr['end']}) {x['change_pct']:+.2f}%" if pr else "no prior-year match"
            lines.append(f"  {m:12} {kind:7} {_fmt(cur['value'], x['unit'])} ({cur['start']}..{cur['end']}, {cur['form']}) {prior}")
    for d in b["documents"]:
        lines.append(f"  doc {d['id']:20} {d['chars']:>7,} chars  filed {d['filing_date']}  {d['url']}")
        lines.append(f"      starts: {d['text'][:90]!r}")
        lines.append(f"      ends:   {d['text'][-90:]!r}")
    lines += [f"  NOTE  {n}" for n in b["financials"].get("notes", [])]
    lines += [f"  ERROR {e}" for e in b["errors"]]
    return "\n".join(lines)


if __name__ == "__main__":
    tk = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    b = build_bundle(tk)
    Path("out").mkdir(exist_ok=True)
    Path(f"out/{b['company']['ticker']}_bundle.json").write_text(json.dumps(b, indent=2))
    print(summarize(b))
