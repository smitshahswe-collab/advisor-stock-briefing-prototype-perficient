import pytest

from app import verify
from app.filings import normalize
from helpers import (FakeVerifierLLM, candidate_sentences, doc, fresh_bundle, metrics_from_bundle)

B = fresh_bundle()
MDNA = doc(B, "10-K:mdna")["text"]
RISK = doc(B, "10-K:risk_factors")["text"]
MS = candidate_sentences(B, "10-K:mdna")
RS = candidate_sentences(B, "10-K:risk_factors")
FIN = metrics_from_bundle(B)


def test_exact_quote_passes():
    assert verify.check_quote(MS[0], MDNA) is True
    assert verify.check_quote(RS[2], RISK) is True


def test_quote_wrong_source_fails():
    assert verify.check_quote(MS[0], RISK) is False


def test_whitespace_and_newlines_ignored():
    words = MS[1].split(" ")
    mangled = "  ".join(words[:4]) + "\n" + " ".join(words[4:8]) + "\n\n  " + " ".join(words[8:]) + "  "
    assert verify.check_quote(mangled, MDNA) is True
    # source with different whitespace than quote
    assert verify.check_quote("net sales increased and decreased widely".replace("net", "Net"),
                              "Net   sales\nincreased  and\tdecreased widely") is True


def test_curly_quotes_and_dashes_normalised():
    src = 'The Company\'s "net sales" rose - driven by services - in all regions.'
    assert verify.check_quote("The Company’s “net sales” rose — driven by services – in all regions.", src) is True
    assert verify.check_quote(src, "The Company’s “net sales” rose — driven by services – in all regions.") is True


def test_real_apostrophe_sentence_with_curly_quote():
    s = next(x for x in RS if "Company's" in x)
    assert verify.check_quote(s.replace("'", "’"), RISK) is True


def test_one_word_altered_fails():
    words = MS[0].split(" ")
    words[len(words) // 2] = "bananas"
    assert verify.check_quote(" ".join(words), MDNA) is False


def test_number_altered_fails():
    src = "Services net sales increased 14% during 2026 compared to 2025."
    assert verify.check_quote("Services net sales increased 15% during 2026 compared to 2025.", src) is False


def test_case_sensitive():
    assert verify.check_quote(MS[0].lower(), MDNA) is False


def test_stitched_from_two_non_adjacent_sentences_fails():
    stitched = MS[0] + " " + MS[len(MS) // 2]
    assert normalize(stitched) not in normalize(MDNA)
    assert verify.check_quote(stitched, MDNA) is False


@pytest.mark.parametrize("q", ["", "   ", "\n", "Net sales", "short quote"])
def test_short_or_empty_quote_fails(q):
    assert verify.check_quote(q, "Net sales and short quote appear in this text.  ") is False


def test_min_length_boundary():
    src = "abcdefghijklmno pqrst"
    assert verify.check_quote("abcdefghijklmn", src) is False   # 14 chars
    assert verify.check_quote("abcdefghijklmno", src) is True    # 15 chars


# ---------------- verify_claims ----------------
def _claim(cid="c1", text="Management describes the results.", cites=None, section="management_discussion", origin="llm"):
    cites = cites if cites is not None else [{"source_id": "10-K:mdna", "quote": MS[0]}]
    return {"id": cid, "section": section, "text": text, "origin": origin,
            "citations": [{"url": "http://x", **c} for c in cites]}


SRC = {"10-K:mdna": MDNA, "10-K:risk_factors": RISK}


def _run(claims, llm=None, fin=None, src=None):
    return verify.verify_claims(claims, src or SRC, FIN if fin is None else fin, llm or FakeVerifierLLM())


def test_all_checks_pass_is_verified():
    (c,) = _run([_claim()])
    v = c.verification
    assert (v.quote_check, v.number_check, v.llm_check, v.status) == ("pass", "not_applicable", "supported", "verified")


def test_quote_fail_means_needs_review():
    bad = MS[0].replace(MS[0].split(" ")[3], "zzzzzz", 1)
    (c,) = _run([_claim(cites=[{"source_id": "10-K:mdna", "quote": bad}])])
    assert c.verification.quote_check == "fail" and c.verification.status == "needs_review"
    assert c.verification.notes


def test_unknown_source_id_fails_quote_check():
    (c,) = _run([_claim(cites=[{"source_id": "10-K:nope", "quote": MS[0]}])])
    assert c.verification.quote_check == "fail" and c.verification.status == "needs_review"


def test_one_bad_citation_among_good_fails():
    (c,) = _run([_claim(cites=[{"source_id": "10-K:mdna", "quote": MS[0]},
                               {"source_id": "10-K:mdna", "quote": "this sentence is not in the filing at all"}])])
    assert c.verification.quote_check == "fail" and c.verification.status == "needs_review"


@pytest.mark.parametrize("verdict", ["unsupported", "unclear"])
def test_llm_not_supported_means_needs_review(verdict):
    (c,) = _run([_claim()], llm=FakeVerifierLLM(default=verdict))
    assert c.verification.quote_check == "pass"
    assert c.verification.llm_check == verdict and c.verification.status == "needs_review"


def test_llm_raises_is_skipped_and_never_verified():
    (c,) = _run([_claim()], llm=FakeVerifierLLM(exc=RuntimeError("boom")))
    assert c.verification.llm_check == "skipped" and c.verification.status == "needs_review"


def test_llm_none_is_never_verified():
    (c,) = verify.verify_claims([_claim()], SRC, FIN, None)
    assert c.verification.status == "needs_review" and c.verification.llm_check == "skipped"


def test_number_fail_means_needs_review():
    (c,) = _run([_claim(text="Management says net sales rose 99.9% this year.")])
    assert c.verification.number_check == "fail" and c.verification.status == "needs_review"


def test_computed_claim_verified_via_xbrl_source():
    rev = next(m for m in FIN if m.id == "revenue.annual")
    lines = verify.xbrl_source_lines(rev)
    src = {**SRC, rev.source_id: "\n".join(lines)}
    claim = _claim(text="Revenue was $478.83B, up 15.06% from $416.16B a year earlier.", section="financial_performance",
                   origin="computed", cites=[{"source_id": rev.source_id, "quote": l} for l in lines])
    (c,) = _run([claim], src=src)
    v = c.verification
    assert (v.quote_check, v.number_check, v.status) == ("pass", "pass", "verified")


def test_computed_claim_with_wrong_number_not_verified():
    rev = next(m for m in FIN if m.id == "revenue.annual")
    lines = verify.xbrl_source_lines(rev)
    src = {**SRC, rev.source_id: "\n".join(lines)}
    claim = _claim(text="Revenue was $578.83B.", section="financial_performance", origin="computed",
                   cites=[{"source_id": rev.source_id, "quote": lines[0]}])
    (c,) = _run([claim], src=src)
    assert c.verification.number_check == "fail" and c.verification.status == "needs_review"


def test_mixed_batch_preserves_order_and_ids():
    claims = [_claim("c1"), _claim("c2", cites=[{"source_id": "zzz", "quote": MS[0]}]), _claim("c3", cites=[{"source_id": "10-K:mdna", "quote": MS[3]}])]
    out = _run(claims, llm=FakeVerifierLLM(verdicts={"c3": "unsupported"}))
    assert [c.id for c in out] == ["c1", "c2", "c3"]
    assert [c.verification.status for c in out] == ["verified", "needs_review", "needs_review"]
