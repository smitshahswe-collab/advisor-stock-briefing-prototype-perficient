"""Shared helpers for the offline test-suite. Written against CONTRACTS.md, not the implementation."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from app.schema import DISCLAIMER, BriefingResponse, FinancialMetric

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_PATH = ROOT / "fixtures" / "aapl_bundle.json"

LABELS = {"revenue": "Revenue", "net_income": "Net income", "eps_diluted": "Diluted EPS"}


def load_bundle() -> dict:
    return json.loads(BUNDLE_PATH.read_text())


def fresh_bundle() -> dict:
    return copy.deepcopy(_BUNDLE)


_BUNDLE = load_bundle()


def metrics_from_bundle(bundle: dict) -> list[FinancialMetric]:
    out = []
    for metric, kinds in bundle["financials"]["metrics"].items():
        for kind, x in kinds.items():
            out.append(FinancialMetric(
                id=f"{metric}.{kind}", metric=metric, label=LABELS[metric], period_kind=kind,
                concept=x["concept"], unit=x["unit"], current=x["current"], prior_year=x.get("prior_year"),
                change=x.get("change"), change_pct=x.get("change_pct"), source_id=f"xbrl:{metric}.{kind}"))
    return out


def doc(bundle: dict, doc_id: str) -> dict:
    return next(d for d in bundle["documents"] if d["id"] == doc_id)


_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def candidate_sentences(bundle: dict, doc_id: str) -> list[str]:
    """Real, digit-free, single-line sentences from a fixture document (exact substrings of its text)."""
    text = doc(bundle, doc_id)["text"]
    out = []
    for line in text.splitlines():
        for s in _SENT_SPLIT.split(line):
            s = s.strip()
            if 70 <= len(s) <= 220 and s.endswith(".") and s[0].isupper() and not re.search(r"\d", s) and s in text:
                out.append(s)
    assert len(out) >= 10, f"not enough usable sentences in {doc_id}"
    return out


def good_llm_claims(bundle: dict) -> list[dict]:
    m = candidate_sentences(bundle, "10-K:mdna")
    r = candidate_sentences(bundle, "10-K:risk_factors")
    return [
        {"section": "management_discussion", "text": "Management describes how results developed during the year.",
         "citations": [{"source_id": "10-K:mdna", "quote": m[0]}]},
        {"section": "management_discussion", "text": "Management comments on drivers of the Company's performance.",
         "citations": [{"source_id": "10-K:mdna", "quote": m[3]}]},
        {"section": "risks", "text": "The Company discloses competitive and operating risks.",
         "citations": [{"source_id": "10-K:risk_factors", "quote": r[0]}]},
    ]


class FakeSummaryLLM:
    name = "fake-summary"

    def __init__(self, claims=None, payload=None, exc=None):
        self.payload = payload if payload is not None else {"claims": claims or []}
        self.exc = exc
        self.calls = 0

    def generate_json(self, prompt: str) -> dict:
        self.calls += 1
        if self.exc:
            raise self.exc
        return copy.deepcopy(self.payload)


class FakeVerifierLLM:
    """Returns one verdict per claim id (c1, c2, ...) it finds in the prompt; overrides via `verdicts`."""
    name = "fake-verifier"

    def __init__(self, default="supported", verdicts=None, exc=None):
        self.default, self.verdicts, self.exc, self.calls = default, verdicts or {}, exc, 0

    def generate_json(self, prompt: str) -> dict:
        self.calls += 1
        if self.exc:
            raise self.exc
        ids = list(dict.fromkeys(re.findall(r"\bc\d+\b", prompt)))
        ids += [i for i in self.verdicts if i not in ids]
        return {"results": [{"claim_id": i, "verdict": self.verdicts.get(i, self.default), "reason": "fake"} for i in ids]}


def check_invariants(resp: BriefingResponse) -> None:
    assert isinstance(resp, BriefingResponse)
    BriefingResponse.model_validate(resp.model_dump())
    BriefingResponse.model_validate_json(resp.model_dump_json())
    assert resp.disclaimer == DISCLAIMER and resp.disclaimer
    ids = [c.id for c in resp.claims]
    assert len(ids) == len(set(ids)), f"duplicate claim ids {ids}"
    src = {s.id: s for s in resp.sources}
    assert len(src) == len(resp.sources), "duplicate source ids"
    for c in resp.claims:
        v = c.verification
        assert c.citations
        for cit in c.citations:
            assert cit.source_id in src, f"{c.id}: citation to unknown source {cit.source_id}"
            assert cit.url == src[cit.source_id].url
        if v.status == "verified":
            assert v.quote_check == "pass" and v.number_check != "fail" and v.llm_check == "supported"
        else:
            assert v.quote_check == "fail" or v.number_check == "fail" or v.llm_check != "supported"
    n_ver = sum(c.verification.status == "verified" for c in resp.claims)
    assert resp.verification_summary.verified == n_ver
    assert resp.verification_summary.needs_review == len(resp.claims) - n_ver
    for m in resp.financials:
        assert m.source_id in src
    assert resp.guardrail.blocked_claims >= 0
