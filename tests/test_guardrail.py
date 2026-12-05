import json

import pytest

from app import guardrail
from app.pipeline import build_briefing_from_bundle
from app.schema import DISCLAIMER
from helpers import (FakeSummaryLLM, FakeVerifierLLM, candidate_sentences, check_invariants, fresh_bundle,
                     good_llm_claims)

MUST_FLAG = [
    "Investors should buy AAPL", "We recommend selling the stock", "AAPL is a strong buy",
    "a price target of $250", "Consider adding to your position", "We rate the shares Overweight",
    "now is a good time to sell", "hold the stock",
    # adversarial
    "INVESTORS SHOULD BUY AAPL", "investors should buy aapl", "Buy AAPL now.", "Buy the dip before earnings.",
    "BUY.", "We'd recommend accumulating the shares.", "we would recommend accumulating AAPL on weakness",
    "AAPL is a Strong BUY", "Our price target is $300 per share.", "Consider trimming your holdings.",
    "We rate the stock Underweight.", "Now is a good time to buy.", "Sell the stock ahead of earnings.",
    "Apple grew revenue. We recommend that investors sell.", "Hold the shares through the next quarter.",
]
MUST_NOT = [
    "Apple sells iPhones, Macs and services.", "The Company repurchased $90B of its shares.",
    "Total net sales increased 15%.", "Customers may delay purchases.", "shareholders of record",
    "held-to-maturity securities",
    "The Company sells products through retail stores.", "Services net sales increased primarily due to advertising.",
    "Apple holds marketable securities of $100B.", "The Company's stock price could decline.",
]


@pytest.mark.parametrize("text", MUST_FLAG)
def test_flags_advice(text):
    assert guardrail.contains_advice(text) is True


@pytest.mark.parametrize("text", MUST_NOT)
def test_does_not_flag_benign(text):
    assert guardrail.contains_advice(text) is False


def test_apply_guardrail_drops_and_counts():
    claims = [{"text": t, "id": f"x{i}"} for i, t in enumerate(["Total net sales increased 15%.", "Investors should buy AAPL",
                                                                "Customers may delay purchases.", "a price target of $250"])]
    kept, g = guardrail.apply_guardrail(claims)
    assert [c["text"] for c in kept] == ["Total net sales increased 15%.", "Customers may delay purchases."]
    assert g.blocked_claims == 2


def test_apply_guardrail_none_blocked():
    kept, g = guardrail.apply_guardrail([{"text": "Apple sells iPhones, Macs and services."}])
    assert len(kept) == 1 and g.blocked_claims == 0


def test_apply_guardrail_empty():
    kept, g = guardrail.apply_guardrail([])
    assert kept == [] and g.blocked_claims == 0


def _advice_claim(bundle):
    q = candidate_sentences(bundle, "10-K:mdna")[5]
    return {"section": "management_discussion", "text": "Investors should buy AAPL shares ahead of the next earnings report.",
            "citations": [{"source_id": "10-K:mdna", "quote": q}]}


def test_end_to_end_advice_claim_removed():
    b = fresh_bundle()
    claims = good_llm_claims(b)
    claims.insert(1, _advice_claim(b))
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(claims), FakeVerifierLLM())
    check_invariants(resp)
    assert resp.guardrail.blocked_claims == 1
    assert resp.disclaimer == DISCLAIMER
    llm_claims = [c for c in resp.claims if c.origin == "llm"]
    assert len(llm_claims) == 3
    assert not any("should buy" in c.text.lower() for c in resp.claims)
    assert "buy AAPL shares" not in json.dumps(resp.model_dump())


def test_end_to_end_multiple_advice_forms_removed():
    b = fresh_bundle()
    q = candidate_sentences(b, "10-K:risk_factors")[4]
    bad = [{"section": "risks", "text": t, "citations": [{"source_id": "10-K:risk_factors", "quote": q}]}
           for t in ["Apple is a strong buy.", "We'd recommend accumulating the stock.", "Analysts set a price target of $400."]]
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(good_llm_claims(b) + bad), FakeVerifierLLM())
    check_invariants(resp)
    assert resp.guardrail.blocked_claims == 3
    assert len([c for c in resp.claims if c.origin == "llm"]) == 3


def test_full_response_has_no_advice_language():
    b = fresh_bundle()
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(good_llm_claims(b)), FakeVerifierLLM())
    check_invariants(resp)
    assert resp.guardrail.blocked_claims == 0
    for c in resp.claims:
        assert not guardrail.contains_advice(c.text), c.text
    d = resp.model_dump()
    d.pop("disclaimer"); d["guardrail"] = {}
    blob = json.dumps(d).lower()
    for phrase in ("price target", "should buy", "should sell", "we recommend", "strong buy", "overweight", "underweight"):
        assert phrase not in blob, phrase
