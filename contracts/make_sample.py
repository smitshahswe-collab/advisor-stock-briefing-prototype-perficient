"""Builds contracts/sample_briefing.json from a real AAPL data bundle and validates it against app/schema.py.
OWNER: lead.  Run: python contracts/make_sample.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.schema import (BriefingResponse, Citation, Claim, Company, FinancialMetric, Guardrail,  # noqa: E402
                        MissingItem, Models, PeriodValue, Quote, Source, Verification, VerificationSummary)

b = json.loads((ROOT / "fixtures/aapl_bundle.json").read_text())
LABELS = {"revenue": "Revenue", "net_income": "Net income", "eps_diluted": "Diluted EPS"}


def xbrl_line(concept, p, unit):
    """Canonical XBRL fact text. Citations of xbrl_fact sources quote these lines exactly."""
    v = int(p["value"]) if float(p["value"]).is_integer() else p["value"]
    return f"{concept} | {p['start']} to {p['end']} | {p['form']} filed {p['filed']} | {v} {unit}"


sources = [Source(id="ticker_map", kind="ticker_map", title="SEC company_tickers.json", url=b["company"]["source_url"]),
           Source(id="quote", kind="market_quote", title="Yahoo Finance quote (may be delayed)", url=b["quote"]["source_url"])]
financials, xbrl_text = [], {}
for metric, kinds in b["financials"]["metrics"].items():
    for kind, x in kinds.items():
        mid = f"{metric}.{kind}"
        sid = f"xbrl:{mid}"
        fm = FinancialMetric(id=mid, metric=metric, label=LABELS[metric], period_kind=kind, concept=x["concept"],
                             unit=x["unit"], current=PeriodValue(**{k: v for k, v in x["current"].items()}),
                             prior_year=PeriodValue(**x["prior_year"]) if x["prior_year"] else None,
                             change=x["change"], change_pct=x["change_pct"], source_id=sid)
        financials.append(fm)
        xbrl_text[sid] = [xbrl_line(x["concept"], x["current"], x["unit"])] + (
            [xbrl_line(x["concept"], x["prior_year"], x["unit"])] if x["prior_year"] else [])
        sources.append(Source(id=sid, kind="xbrl_fact", title=f"SEC XBRL company facts - {LABELS[metric]} ({kind})",
                              url=b["financials"]["source_url"], form=x["current"]["form"]))
docs = {d["id"]: d for d in b["documents"]}
for d in b["documents"]:
    sec_title = "Item 1A Risk Factors" if d["section"] == "risk_factors" else "Item 7 MD&A"
    sources.append(Source(id=d["id"], kind="filing_section", title=f"Form {d['form']} (filed {d['filing_date']}) - {sec_title}",
                          url=d["url"], form=d["form"], section=d["section"], filing_date=d["filing_date"],
                          period_of_report=d["period_of_report"], truncated=d["truncated"]))
src_url = {s.id: s.url for s in sources}


def cite(sid, quote):
    if sid.startswith("xbrl:"):
        assert quote in xbrl_text[sid], quote
    else:
        assert " ".join(quote.split()) in " ".join(docs[sid]["text"].split()), quote
    return Citation(source_id=sid, url=src_url[sid], quote=quote)


OK = dict(status="verified", quote_check="pass", llm_check="supported")
rev = next(f for f in financials if f.id == "revenue.annual")
eps_q = next(f for f in financials if f.id == "eps_diluted.quarter")
claims = [
    Claim(id="c1", section="financial_performance", origin="computed",
          text=f"Revenue was $478.83B for the fiscal year ended {rev.current.end}, up 15.06% from $416.16B a year earlier.",
          citations=[cite(rev.source_id, xbrl_text[rev.source_id][0]), cite(rev.source_id, xbrl_text[rev.source_id][1])],
          verification=Verification(**OK, number_check="pass")),
    Claim(id="c2", section="financial_performance", origin="computed",
          text=f"Diluted EPS was $2.02 for the quarter ended {eps_q.current.end}, up 28.66% from $1.57 in the same quarter a year earlier.",
          citations=[cite(eps_q.source_id, xbrl_text[eps_q.source_id][0]), cite(eps_q.source_id, xbrl_text[eps_q.source_id][1])],
          verification=Verification(**OK, number_check="pass")),
    Claim(id="c3", section="management_discussion", origin="llm",
          text="Management attributes higher Services net sales in fiscal 2026 mainly to advertising and cloud services.",
          citations=[cite("10-K:mdna", "Services net sales increased during 2026 compared to 2025 primarily due to higher net sales from advertising and cloud services.")],
          verification=Verification(**OK, number_check="not_applicable")),
    Claim(id="c4", section="risks", origin="llm",
          text="New U.S. tariffs announced since 2025, and reciprocal tariffs by other countries, are a disclosed risk.",
          citations=[cite("10-K:risk_factors", "Beginning in the second quarter of 2025, new tariffs were announced on imports to the U.S., including additional tariffs on imports from China mainland, India, Japan, South Korea, Taiwan, Vietnam and the European Union (\"EU\"), among others.")],
          verification=Verification(**OK, number_check="pass")),
    Claim(id="c5", section="risks", origin="llm",
          text="Apple expects its gross margins to decline next year because of price competition.",
          citations=[cite("10-K:risk_factors", "The Company's products and services are offered in highly competitive global markets characterized by aggressive price competition, downward pressure on gross margins, continual improvement in product performance, and price sensitivity on the part of consumers and businesses.")],
          verification=Verification(status="needs_review", quote_check="pass", number_check="not_applicable", llm_check="unsupported",
                                    notes=["Verifier: the quote describes competitive pressure on margins; it does not state an expectation that margins will decline next year."])),
    Claim(id="c6", section="management_discussion", origin="llm",
          text="Services gross margin percentage rose 3% in 2026, helped by a different mix of services.",
          citations=[Citation(source_id="10-K:mdna", url=src_url["10-K:mdna"],
                              quote="Services gross margin percentage increased during 2026 compared to 2025 primarily due to a different mix of services, partially offset by higher costs.")],
          verification=Verification(status="needs_review", quote_check="pass", number_check="fail", llm_check="unclear",
                                    notes=["Number 3% not found in the cited quote or in XBRL financials."])),
]
n_ok = sum(c.verification.status == "verified" for c in claims)
q = b["quote"]
resp = BriefingResponse(
    ticker="AAPL",
    company=Company(**b["company"]),
    generated_at=b["generated_at"],
    quote=Quote(**{k: v for k, v in q.items() if k != "ticker"}),
    financials=financials, claims=claims, sources=sources,
    verification_summary=VerificationSummary(verified=n_ok, needs_review=len(claims) - n_ok),
    guardrail=Guardrail(blocked_claims=1, notes=["Removed 1 summary claim containing recommendation language (\"buy\")."]),
    missing_data=[MissingItem(field="10-Q", reason="No 10-Q filed after the latest 10-K (filed 2026-11-03); latest quarter figures come from the prior 10-Q."),
                  MissingItem(field="10-K:risk_factors", reason="Section truncated to 80,000 of 86,552 characters for the LLM input.")],
    models=Models(summary="gemini-3.5-flash", verifier="gemini-3.5-flash"),
)
out = ROOT / "contracts/sample_briefing.json"
out.write_text(resp.model_dump_json(indent=2))
(ROOT / "contracts/briefing.schema.json").write_text(json.dumps(BriefingResponse.model_json_schema(), indent=2))
BriefingResponse.model_validate_json(out.read_text())  # round-trip check
print(f"wrote {out.relative_to(ROOT)}: {len(claims)} claims, {len(financials)} metrics, {len(sources)} sources - valid")
