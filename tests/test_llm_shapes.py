"""Regression tests: LLM JSON shapes seen in the wild (bare lists, malformed/omitted items)."""
import re

import pytest

from app.pipeline import build_briefing_from_bundle
from helpers import FakeSummaryLLM, check_invariants, fresh_bundle, good_llm_claims


class ShapedVerifier:
    name = "shaped-verifier"

    def __init__(self, shape="list", override=None, drop=(), mutate=None):
        self.shape, self.override, self.drop, self.mutate, self.calls = shape, override or {}, set(drop), mutate or {}, 0

    def generate_json(self, prompt):
        self.calls += 1
        ids = list(dict.fromkeys(re.findall(r"\bc\d+\b", prompt)))
        items = []
        for i in ids:
            if i in self.drop:
                continue
            item = {"claim_id": i, "verdict": self.override.get(i, "supported"), "reason": "fake"}
            if i in self.mutate:
                item = self.mutate[i](item)
            items.append(item)
        return items if self.shape == "list" else {"results": items}


def run(verifier, summary=None):
    b = fresh_bundle()
    resp = build_briefing_from_bundle(b, summary or FakeSummaryLLM(good_llm_claims(b)), verifier)
    check_invariants(resp)
    return resp


def by_id(resp):
    return {c.id: c for c in resp.claims}


def test_verifier_bare_list_all_supported():
    resp = run(ShapedVerifier("list"))
    assert resp.models.verifier == "shaped-verifier"
    assert resp.verification_summary.verified == len(resp.claims) > 0
    assert all(c.verification.llm_check == "supported" for c in resp.claims)


def test_verifier_bare_list_respects_verdicts():
    resp = run(ShapedVerifier("list", override={"c7": "unsupported", "c8": "unclear"}))
    c = by_id(resp)
    assert c["c7"].verification.llm_check == "unsupported" and c["c7"].verification.status == "needs_review"
    assert c["c8"].verification.llm_check == "unclear" and c["c8"].verification.status == "needs_review"
    assert c["c1"].verification.status == "verified" and c["c9"].verification.status == "verified"
    assert not any(x.verification.llm_check == "skipped" for x in resp.claims)
    assert resp.models.verifier == "shaped-verifier"


def test_summary_bare_list_of_claims():
    b = fresh_bundle()
    resp = run(ShapedVerifier("dict"), summary=FakeSummaryLLM(payload=good_llm_claims(b)))
    llm = [c for c in resp.claims if c.origin == "llm"]
    assert len(llm) == 3
    assert resp.models.summary == "fake-summary"
    assert "llm_summary" not in [m.field for m in resp.missing_data]


def test_both_bare_lists():
    b = fresh_bundle()
    resp = run(ShapedVerifier("list"), summary=FakeSummaryLLM(payload=good_llm_claims(b)))
    assert len([c for c in resp.claims if c.origin == "llm"]) == 3
    assert resp.verification_summary.verified == len(resp.claims)


@pytest.mark.parametrize("shape", ["dict", "list"])
@pytest.mark.parametrize("bad", [
    lambda i: {k: v for k, v in i.items() if k != "claim_id"},
    lambda i: {**i, "verdict": "totally_bogus"},
    lambda i: {**i, "verdict": None},
    lambda i: "garbage",
])
def test_one_malformed_item_only_affects_that_claim(shape, bad):
    resp = run(ShapedVerifier(shape, mutate={"c7": bad}))
    c = by_id(resp)
    assert c["c7"].verification.status == "needs_review"
    assert c["c7"].verification.llm_check in ("skipped", "unclear")
    for cid, claim in c.items():
        if cid != "c7":
            assert claim.verification.status == "verified", (cid, claim.verification)


@pytest.mark.parametrize("shape", ["dict", "list"])
def test_verifier_omits_claim_id(shape):
    resp = run(ShapedVerifier(shape, drop={"c8"}))
    c = by_id(resp)
    assert c["c8"].verification.status == "needs_review"
    assert c["c8"].verification.llm_check in ("skipped", "unclear")
    assert resp.verification_summary.verified == len(resp.claims) - 1


def test_verifier_omits_all_ids_never_verified():
    resp = run(ShapedVerifier("list", drop={f"c{i}" for i in range(1, 30)}))
    assert resp.verification_summary.verified == 0


@pytest.mark.parametrize("payload", [[], {}, {"results": None}, {"results": "x"}, "text", 5, None])
def test_verifier_garbage_payload_never_verifies(payload):
    class V:
        name = "garbage"
        def generate_json(self, prompt): return payload
    resp = run(V())
    assert resp.verification_summary.verified == 0
