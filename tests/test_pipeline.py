import json

import pytest

from app.pipeline import build_briefing_from_bundle
from app.schema import BriefingResponse
from helpers import (FakeSummaryLLM, FakeVerifierLLM, candidate_sentences, check_invariants, fresh_bundle,
                     good_llm_claims)


def run(b=None, summary="default", verifier="default"):
    b = b or fresh_bundle()
    s = FakeSummaryLLM(good_llm_claims(b)) if summary == "default" else summary
    v = FakeVerifierLLM() if verifier == "default" else verifier
    return build_briefing_from_bundle(b, s, v)


def fields(resp):
    return [m.field for m in resp.missing_data]


# ---------- normal run ----------
def test_normal_run_invariants_and_content():
    b = fresh_bundle()
    resp = run(b)
    check_invariants(resp)
    assert resp.ticker == "AAPL" and resp.company.cik == "0000320193"
    assert resp.models.summary == "fake-summary" and resp.models.verifier == "fake-verifier"
    assert len(resp.financials) == 6
    computed = [c for c in resp.claims if c.origin == "computed"]
    llm = [c for c in resp.claims if c.origin == "llm"]
    assert len(computed) >= 3 and len(llm) == 3
    assert all(c.section == "financial_performance" for c in computed)
    assert {c.section for c in llm} == {"management_discussion", "risks"}
    assert all(c.verification.status == "verified" for c in resp.claims), [
        (c.id, c.text, c.verification.model_dump()) for c in resp.claims if c.verification.status != "verified"]
    assert resp.quote is not None and resp.quote.price == b["quote"]["price"]
    assert "may be delayed" in resp.quote.label


def test_computed_claims_use_fixture_numbers():
    resp = run()
    text = " ".join(c.text for c in resp.claims if c.origin == "computed")
    assert "478.83" in text and "15.06" in text


def test_financial_change_values_recomputed():
    resp = run()
    for m in resp.financials:
        assert m.prior_year is not None
        assert m.change == pytest.approx(m.current.value - m.prior_year.value, abs=1e-6)
        assert m.change_pct == pytest.approx((m.current.value - m.prior_year.value) / abs(m.prior_year.value) * 100, abs=0.0051)


def test_citation_urls_come_from_sources_not_llm():
    b = fresh_bundle()
    claims = good_llm_claims(b)
    for c in claims:
        for cit in c["citations"]:
            cit["url"] = "https://evil.example.com/fake"
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(claims), FakeVerifierLLM())
    check_invariants(resp)
    assert "evil.example.com" not in resp.model_dump_json()


def test_truncated_source_flagged():
    resp = run()
    src = {s.id: s for s in resp.sources}
    assert src["10-K:risk_factors"].truncated is True and src["10-K:mdna"].truncated is False
    assert any("risk_factors" in f for f in fields(resp))


def test_fabricated_llm_quote_needs_review():
    b = fresh_bundle()
    claims = good_llm_claims(b)
    claims[0]["citations"][0]["quote"] = "Apple's profits tripled because of a secret new product line."
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(claims), FakeVerifierLLM())
    check_invariants(resp)
    bad = [c for c in resp.claims if c.origin == "llm" and c.verification.quote_check == "fail"]
    assert len(bad) == 1 and bad[0].verification.status == "needs_review"
    assert resp.verification_summary.needs_review >= 1


def test_llm_claim_with_wrong_number_needs_review():
    b = fresh_bundle()
    claims = good_llm_claims(b)
    claims[0]["text"] = "Management says services net sales rose 87%."
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(claims), FakeVerifierLLM())
    check_invariants(resp)
    c = next(c for c in resp.claims if "87%" in c.text)
    assert c.verification.number_check == "fail" and c.verification.status == "needs_review"


def test_claim_with_unknown_source_id():
    b = fresh_bundle()
    claims = good_llm_claims(b)
    claims[0]["citations"][0]["source_id"] = "10-K:does_not_exist"
    resp = build_briefing_from_bundle(b, FakeSummaryLLM(claims), FakeVerifierLLM())
    check_invariants(resp)  # no citation may reference a source missing from `sources`
    for c in resp.claims:
        if c.origin == "llm" and any(ci.source_id == "10-K:does_not_exist" for ci in c.citations):
            pytest.fail("citation to unknown source leaked into response")


def test_verifier_unsupported_reflected():
    resp = run(verifier=FakeVerifierLLM(default="unsupported"))
    check_invariants(resp)
    assert resp.verification_summary.verified == 0
    assert all(c.verification.llm_check == "unsupported" for c in resp.claims)


def test_verifier_raises_graceful():
    resp = run(verifier=FakeVerifierLLM(exc=RuntimeError("down")))
    check_invariants(resp)
    assert resp.verification_summary.verified == 0
    assert all(c.verification.llm_check == "skipped" for c in resp.claims)


# ---------- missing data ----------
def test_quote_none():
    b = fresh_bundle()
    b["quote"] = None
    resp = run(b)
    check_invariants(resp)
    assert resp.quote is None and "quote" in fields(resp)


def test_metric_without_prior_year():
    b = fresh_bundle()
    m = b["financials"]["metrics"]["eps_diluted"]["quarter"]
    m["prior_year"], m["change"], m["change_pct"] = None, None, None
    resp = run(b)
    check_invariants(resp)
    fm = next(f for f in resp.financials if f.id == "eps_diluted.quarter")
    assert fm.prior_year is None and fm.change is None and fm.change_pct is None
    assert "eps_diluted.quarter.prior_year" in fields(resp)
    assert any(c.origin == "computed" for c in resp.claims)


def test_all_metrics_without_prior_year():
    b = fresh_bundle()
    for kinds in b["financials"]["metrics"].values():
        for m in kinds.values():
            m["prior_year"], m["change"], m["change_pct"] = None, None, None
    resp = run(b)
    check_invariants(resp)
    assert sum(f.endswith(".prior_year") for f in fields(resp)) == 6


def test_no_documents():
    b = fresh_bundle()
    b["documents"] = []
    s = FakeSummaryLLM(good_llm_claims(fresh_bundle()))
    resp = build_briefing_from_bundle(b, s, FakeVerifierLLM())
    check_invariants(resp)
    assert not [c for c in resp.claims if c.origin == "llm"]
    assert [c for c in resp.claims if c.origin == "computed"]
    f = " ".join(fields(resp)).lower()
    assert "mdna" in f or "risk_factors" in f or "llm_summary" in f
    assert resp.missing_data


def test_one_document_missing():
    b = fresh_bundle()
    full = fresh_bundle()
    b["documents"] = [d for d in b["documents"] if d["id"] != "10-K:mdna"]
    resp = run(b, summary=FakeSummaryLLM(good_llm_claims(full)))
    check_invariants(resp)
    assert any("mdna" in f for f in fields(resp))
    assert not any(ci.source_id == "10-K:mdna" for c in resp.claims for ci in c.citations)


def test_no_llms_only_computed_claims():
    resp = run(summary=None, verifier=None)
    check_invariants(resp)
    assert resp.claims and all(c.origin == "computed" for c in resp.claims)
    assert resp.models.summary is None
    assert "llm_summary" in fields(resp)
    assert all(c.verification.status != "verified" for c in resp.claims)
    assert all(c.verification.llm_check == "skipped" for c in resp.claims)
    assert resp.verification_summary.verified == 0
    assert resp.disclaimer


def test_summary_without_verifier_nothing_verified():
    resp = run(verifier=None)
    check_invariants(resp)
    assert resp.verification_summary.verified == 0


@pytest.mark.parametrize("payload", [
    {}, {"claims": None}, {"claims": "not a list"}, {"claims": [None, 5, "x"]},
    {"claims": [{"text": "no section or citations"}]},
    {"claims": [{"section": "risks", "text": "t", "citations": []}]},
    {"claims": [{"section": "bogus_section", "text": "t", "citations": [{"source_id": "10-K:mdna", "quote": "x"}]}]},
    {"claims": [{"section": "risks", "text": "t", "citations": "oops"}]},
    {"claims": [{"section": "risks", "text": "t", "citations": [{"quote": "missing source id"}]}]},
    {"claims": [{"section": "financial_performance", "text": "LLM must not write financial claims", "citations": [{"source_id": "10-K:mdna", "quote": "x"}]}]},
])
def test_malformed_summary_payload_graceful(payload):
    resp = run(summary=FakeSummaryLLM(payload=payload))
    check_invariants(resp)
    assert any(c.origin == "computed" for c in resp.claims)
    assert not any(c.text == "LLM must not write financial claims" and c.section == "financial_performance" and c.origin == "llm" for c in resp.claims)


def test_summary_llm_raises_graceful():
    resp = run(summary=FakeSummaryLLM(exc=RuntimeError("quota")))
    check_invariants(resp)
    assert not [c for c in resp.claims if c.origin == "llm"]
    assert any(c.origin == "computed" for c in resp.claims)
    assert "llm_summary" in fields(resp)


def test_response_is_json_serialisable_and_roundtrips():
    resp = run()
    again = BriefingResponse.model_validate(json.loads(resp.model_dump_json()))
    assert again == resp


def test_does_not_mutate_input_bundle():
    b = fresh_bundle()
    before = json.dumps(b, sort_keys=True)
    run(b)
    assert json.dumps(b, sort_keys=True) == before
