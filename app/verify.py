"""Claim verification: quote exists in source, numbers trace to quote/XBRL, second LLM judges support."""
from __future__ import annotations

import json
import re
from typing import Literal

from .filings import normalize
from .llm import unwrap
from .schema import Citation, Claim, FinancialMetric, Verification

TOL = 0.005  # relative tolerance for number matching
_SCALE = {"trillion": 1e12, "t": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9,
          "million": 1e6, "mm": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3}
_NUM = re.compile(r"(?<![\w.])(\$?)(\d[\d,]*(?:\.\d+)?)(?:\s*(%|percent\b|trillion\b|billion\b|million\b|thousand\b|bn\b|mm\b|[TBMK]\b))?(?![\w])")
_IGNORE = re.compile(r"\d{4}-\d{2}-\d{2}|\b10-[KQ]\b|\bItem\s+\d+[A-C]?\b", re.I)


def _flat(text: str) -> str:
    return " ".join(normalize(text).split())


def check_quote(quote: str, source_text: str) -> bool:
    q = _flat(quote)
    return len(q) >= 15 and q in _flat(source_text)


def extract_numbers(text: str) -> list[float]:
    text = _IGNORE.sub(" ", text)
    out = []
    for m in _NUM.finditer(text):
        dollar, num, unit = m.groups()
        if num.endswith(","):
            continue
        value = float(num.replace(",", ""))
        if not dollar and not unit and "," not in num and "." not in num and 1900 <= value <= 2100:
            continue  # bare year
        if unit and unit.lower() in _SCALE:
            value *= _SCALE[unit.lower()]
        out.append(value)
    return out


def _close(a: float, b: float) -> bool:
    a, b = abs(a), abs(b)
    return abs(a - b) <= TOL * max(a, b)


def check_numbers(claim_text: str, quotes: list[str], financials: list[FinancialMetric]
                  ) -> Literal["pass", "fail", "not_applicable"]:
    nums = extract_numbers(claim_text)
    if not nums:
        return "not_applicable"
    known = [n for q in quotes for n in extract_numbers(q)]
    for f in financials:
        known += [f.current.value, f.change, f.change_pct] + ([f.prior_year.value] if f.prior_year else [])
    known = [k for k in known if k is not None]
    return "pass" if all(any(_close(n, k) for k in known) for n in nums) else "fail"


def xbrl_source_lines(metric: FinancialMetric) -> list[str]:
    def line(p) -> str:
        v = int(p.value) if float(p.value).is_integer() else p.value
        return f"{metric.concept} | {p.start} to {p.end} | {p.form} filed {p.filed} | {v} {metric.unit}"
    return [line(p) for p in (metric.current, metric.prior_year) if p]


def _llm_verdicts(claims: list[dict], llm) -> dict[str, tuple[str, str]]:
    """One batched call. Returns {claim_id: (verdict, reason)}; raises on LLM failure."""
    items = [{"claim_id": c["id"], "claim": c["text"], "quotes": [x["quote"] for x in c["citations"]]} for c in claims]
    prompt = (
        "You are a strict fact-checker. For each claim, decide whether the quoted source excerpts fully support it. "
        "Judge ONLY from the quotes. 'supported' = every statement in the claim follows from the quotes; "
        "'unsupported' = the claim says something the quotes do not say or contradict; 'unclear' = ambiguous.\n"
        'Return JSON: {"results":[{"claim_id":"...","verdict":"supported|unsupported|unclear","reason":"one short sentence"}]}\n\n'
        f"CLAIMS:\n{json.dumps(items, indent=1)}")
    results = unwrap(llm.generate_json(prompt), "results")
    return {str(r["claim_id"]): (r.get("verdict", "unclear"), r.get("reason", "")) for r in results if "claim_id" in r}


def verify_claims(claims: list[dict], source_texts: dict[str, str], financials: list[FinancialMetric], llm) -> list[Claim]:
    verdicts: dict[str, tuple[str, str]] | None = None
    err = ""
    if llm is not None and claims:
        try:
            verdicts = _llm_verdicts(claims, llm)
        except Exception as e:
            verdicts, err = None, f" ({type(e).__name__})"
    out = []
    for c in claims:
        notes, cites = [], c["citations"]
        bad = [x for x in cites if x["source_id"] not in source_texts
               or not check_quote(x["quote"], source_texts[x["source_id"]])]
        quote_check = "fail" if bad or not cites else "pass"
        for x in bad:
            why = "unknown source" if x["source_id"] not in source_texts else "quote not found in source"
            notes.append(f"{why}: {x['source_id']}")
        number_check = check_numbers(c["text"], [x["quote"] for x in cites], financials)
        if number_check == "fail":
            notes.append("A number in the claim was not found in the cited quotes or XBRL financials.")
        if verdicts is None:
            llm_check = "skipped"
            notes.append(f"Verifier LLM unavailable{err}; claim not independently checked.")
        else:
            llm_check, reason = verdicts.get(c["id"], ("unclear", "Verifier returned no verdict."))
            if llm_check not in ("supported", "unsupported", "unclear"):
                llm_check = "unclear"
            if llm_check != "supported":
                notes.append(f"Verifier: {reason}".strip())
        ok = quote_check == "pass" and number_check != "fail" and llm_check == "supported"
        out.append(Claim(
            id=c["id"], section=c["section"], text=c["text"], origin=c["origin"],
            citations=[Citation(source_id=x["source_id"], url=x.get("url", ""), quote=x["quote"]) for x in cites],
            verification=Verification(status="verified" if ok else "needs_review", quote_check=quote_check,
                                      number_check=number_check, llm_check=llm_check, notes=notes)))
    return out
