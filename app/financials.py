"""Revenue, net income, diluted EPS from SEC XBRL companyfacts, with period matching done in code."""
from __future__ import annotations

from datetime import date, timedelta

from . import sec

METRICS = {
    # metric: (candidate us-gaap concepts in preference order, unit)
    "revenue": (["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                 "RevenuesNetOfInterestExpense", "SalesRevenueNet",
                 "RevenueFromContractWithCustomerIncludingAssessedTax"], "USD"),
    "net_income": (["NetIncomeLoss", "ProfitLoss"], "USD"),
    "eps_diluted": (["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"], "USD/shares"),
}
PERIOD_DAYS = {"annual": (350, 380), "quarter": (80, 100)}  # excludes 6- and 9-month YTD facts
ALLOWED_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A"}
# Fiscal-year figures only from annual reports: some 10-Qs tag trailing-twelve-month values with a ~365-day period.
FORMS_BY_KIND = {"annual": {"10-K", "10-K/A"}, "quarter": ALLOWED_FORMS}
# A period this much older than the freshest period seen for that kind is treated as stale (dropped tag).
STALE_DAYS = {"annual": 200, "quarter": 120}


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _periods(facts: list[dict], kind: str) -> dict[tuple[str, str], dict]:
    """Discrete periods of one length, deduped by (start, end) keeping the latest-filed value (restatements win)."""
    lo, hi = PERIOD_DAYS[kind]
    out: dict[tuple[str, str], dict] = {}
    for f in facts:
        if f.get("form") not in FORMS_BY_KIND[kind] or "start" not in f:
            continue
        if not lo <= (_d(f["end"]) - _d(f["start"])).days <= hi:
            continue
        k = (f["start"], f["end"])
        if k not in out or f["filed"] > out[k]["filed"]:
            out[k] = f
    return out


def latest_with_prior(facts: list[dict], kind: str) -> tuple[dict, dict | None] | None:
    """Most recent period and the same period one year earlier (end date within +/-15 days)."""
    periods = _periods(facts, kind)
    if not periods:
        return None
    cur = max(periods.values(), key=lambda f: f["end"])
    target = _d(cur["end"]) - timedelta(days=365)
    prior = [f for f in periods.values() if abs((_d(f["end"]) - target).days) <= 15]
    return cur, (min(prior, key=lambda f: abs((_d(f["end"]) - target).days)) if prior else None)


def pct_change(cur: float, prior: float | None) -> float | None:
    if prior in (None, 0):
        return None
    return round((cur - prior) / abs(prior) * 100, 2)


def _filing_index(cik: str, accn: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/{accn}-index.htm"


def _point(cik: str, f: dict) -> dict:
    return {"value": f["val"], "start": f["start"], "end": f["end"], "fiscal_year": f.get("fy"),
            "fiscal_period": f.get("fp"), "form": f["form"], "filed": f["filed"], "accession": f["accn"],
            "filing_url": _filing_index(cik, f["accn"])}


def get_financials(cik: str) -> dict:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    out: dict = {"source_url": url, "metrics": {}, "notes": []}
    try:
        gaap = sec.get_json(url).get("facts", {}).get("us-gaap", {})
    except sec.NotFoundError:
        out["notes"].append("No SEC XBRL company facts for this filer (typical for funds, ETFs and trusts).")
        return out
    if not gaap:
        out["notes"].append("No US-GAAP XBRL facts (foreign filers report under IFRS on Form 20-F).")
        return out
    found: dict[tuple[str, str], tuple[str, tuple]] = {}
    for metric, (concepts, unit) in METRICS.items():
        for kind in ("annual", "quarter"):
            # Companies switch revenue tags over time: use whichever concept has the freshest period.
            for c in concepts:
                pair = latest_with_prior(gaap.get(c, {}).get("units", {}).get(unit, []), kind)
                if pair and ((metric, kind) not in found or pair[0]["end"] > found[(metric, kind)][1][0]["end"]):
                    found[(metric, kind)] = (c, pair)
    newest = {k: max((v[1][0]["end"] for (m, kk), v in found.items() if kk == k), default=None)
              for k in ("annual", "quarter")}
    for (metric, kind), (concept, (cur, prior)) in found.items():
        unit = METRICS[metric][1]
        if (_d(newest[kind]) - _d(cur["end"])).days > STALE_DAYS[kind]:
            out["notes"].append(f"{metric}/{kind}: latest us-gaap:{concept} period ends {cur['end']}, "
                                f"older than other metrics ({newest[kind]}); omitted as stale")
            continue
        out["metrics"].setdefault(metric, {})[kind] = {
            "concept": f"us-gaap:{concept}",
            "unit": unit,
            "current": _point(cik, cur),
            "prior_year": _point(cik, prior) if prior else None,
            "change": round(cur["val"] - prior["val"], 4) if prior else None,
            "change_pct": pct_change(cur["val"], prior["val"] if prior else None),
        }
    for metric, (concepts, _) in METRICS.items():
        kinds = [k for k in ("annual", "quarter") if (metric, k) not in found]
        if len(kinds) == 2:
            out["notes"].append(f"{metric}: not reported in SEC XBRL (none of us-gaap:{', '.join(concepts)} found "
                                "in 10-K/10-Q filings)")
        elif kinds:
            src = "10-K (annual report)" if kinds[0] == "annual" else "10-Q (quarterly report)"
            out["notes"].append(f"{metric}/{kinds[0]}: no {src} value tagged in SEC XBRL")
    return out
