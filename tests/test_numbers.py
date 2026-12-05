import pytest

from app import verify
from app.financials import latest_with_prior, pct_change
from helpers import fresh_bundle, metrics_from_bundle

METRICS = {m.id: m for m in metrics_from_bundle(fresh_bundle())}
REV = METRICS["revenue.annual"]  # 478,834,000,000 vs 416,161,000,000


@pytest.mark.parametrize("text,expected", [
    ("$478.83B", [478.83e9]),
    ("Revenue was $478.83 billion", [478.83e9]),
    ("$1.2 trillion", [1.2e12]),
    ("$90 million", [9e7]),
    ("$90M", [9e7]),
    ("15.06%", [15.06]),
    ("EPS of $2.02", [2.02]),
    ("1,234 stores", [1234]),
    ("$1,234 million", [1.234e9]),
    ("Revenue of $478.83B in fiscal 2026 rose 15.06%", [478.83e9, 15.06]),
    ("quarter ended 2026-06-27, up 28.66% from $1.57", [28.66, 1.57]),
])
def test_extract_numbers_scaling(text, expected):
    assert sorted(verify.extract_numbers(text)) == pytest.approx(sorted(expected))


@pytest.mark.parametrize("text", [
    "fiscal 2026", "in 2025", "Q3", "the Q3 results", "see Item 1A", "Item 1A Risk Factors",
    "on 2026-09-26", "third quarter of fiscal 2026", "No figures here at all.",
])
def test_extract_numbers_ignores_years_quarters_items_dates(text):
    assert verify.extract_numbers(text) == []


def test_extract_numbers_mixed_ignores_noise():
    got = verify.extract_numbers("Q3 fiscal 2026 revenue (Item 1A) was $109.4B, filed 2026-07-31")
    assert got == pytest.approx([109.4e9])


def test_check_numbers_not_applicable_without_numbers():
    assert verify.check_numbers("Management discusses services growth in fiscal 2026.", [], []) == "not_applicable"
    assert verify.check_numbers("Item 1A covers Q3 risks.", ["whatever 5"], list(METRICS.values())) == "not_applicable"


def test_check_numbers_matches_financials_exact_and_rounded():
    fin = list(METRICS.values())
    assert verify.check_numbers("Revenue was $478.83B.", [], fin) == "pass"
    assert verify.check_numbers("Revenue was $478.8B.", [], fin) == "pass"
    assert verify.check_numbers("Revenue was $478.834 billion.", [], fin) == "pass"
    assert verify.check_numbers("A year earlier revenue was $416.16B.", [], fin) == "pass"


def test_check_numbers_change_and_change_pct_pass():
    fin = list(METRICS.values())
    assert verify.check_numbers("Revenue grew by $62.67B.", [], fin) == "pass"
    assert verify.check_numbers("Revenue grew 15.06%.", [], fin) == "pass"
    assert verify.check_numbers("Revenue rose $62.67B or 15.06%.", [], fin) == "pass"


@pytest.mark.parametrize("factor,expected", [
    (1.003, "pass"), (0.997, "pass"), (1.0049, "pass"),
    (1.0075, "fail"), (0.992, "fail"), (1.02, "fail"),
])
def test_check_numbers_half_percent_tolerance(factor, expected):
    claimed = REV.current.value * factor / 1e9
    claim = f"Revenue was ${claimed:.4f}B."
    assert verify.check_numbers(claim, [], [REV]) == expected


def test_check_numbers_wrong_number_fails():
    assert verify.check_numbers("Revenue was $500B.", [], list(METRICS.values())) == "fail"


def test_check_numbers_one_right_one_wrong_fails():
    fin = list(METRICS.values())
    assert verify.check_numbers("Revenue was $478.83B, up 25%.", [], fin) == "fail"
    assert verify.check_numbers("Revenue was $400B, up 15.06%.", [], fin) == "fail"


def test_check_numbers_traced_to_quote():
    quotes = ["Services gross margin percentage increased to 75.4% during 2026."]
    assert verify.check_numbers("Services gross margin was 75.4%.", quotes, []) == "pass"
    assert verify.check_numbers("Services gross margin was 73%.", quotes, []) == "fail"


def test_check_numbers_quote_scaling_matches():
    assert verify.check_numbers("The Company repurchased $90B of shares.", ["repurchased $90 billion of its common stock"], []) == "pass"
    assert verify.check_numbers("The Company repurchased $90B of shares.", ["repurchased $90 million of its common stock"], []) == "fail"


def test_check_numbers_eps():
    fin = list(METRICS.values())
    assert verify.check_numbers("Diluted EPS was $2.02, up from $1.57.", [], fin) == "pass"
    assert verify.check_numbers("Diluted EPS was $2.50.", [], fin) == "fail"


def test_check_numbers_years_dates_do_not_cause_failures():
    assert verify.check_numbers("Revenue was $478.83B for the year ended 2026-09-26 (fiscal 2026).", [], list(METRICS.values())) == "pass"


@pytest.mark.parametrize("mid", sorted(METRICS))
def test_fixture_change_and_pct_recomputed(mid):
    m = METRICS[mid]
    assert m.prior_year is not None
    assert m.change == pytest.approx(m.current.value - m.prior_year.value, rel=1e-9, abs=1e-9)
    expected_pct = (m.current.value - m.prior_year.value) / abs(m.prior_year.value) * 100
    assert m.change_pct == pytest.approx(expected_pct, abs=0.0051)


def test_pct_change_function_matches_fixture():
    for m in METRICS.values():
        assert pct_change(m.current.value, m.prior_year.value) == pytest.approx(m.change_pct, abs=0.0051)


def test_period_matching_prior_year_and_nothing_found():
    def f(s, e, v, form="10-Q"):
        return {"start": s, "end": e, "val": v, "filed": "2026-01-01", "form": form, "accn": "x"}

    cur, prior = latest_with_prior([f("2026-03-29", "2026-06-27", 109), f("2025-03-30", "2025-06-28", 94)], "quarter")
    assert (cur["val"], prior["val"]) == (109, 94)
    # a quarter two years earlier is not a "prior year" match
    _, prior = latest_with_prior([f("2026-03-29", "2026-06-27", 109), f("2024-03-30", "2024-06-28", 80)], "quarter")
    assert prior is None
    # a half-year-earlier quarter is not a match either
    _, prior = latest_with_prior([f("2026-03-29", "2026-06-27", 109), f("2025-09-28", "2025-12-27", 120)], "quarter")
    assert prior is None
    assert latest_with_prior([], "annual") is None


def test_xbrl_source_lines_format():
    lines = verify.xbrl_source_lines(REV)
    assert "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax | 2025-09-28 to 2026-09-26 | 10-K filed 2026-11-03 | 478834000000 USD" in lines
    assert "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax | 2024-09-29 to 2025-09-27 | 10-K filed 2026-11-03 | 416161000000 USD" in lines
    assert len(lines) == 2
    eps = verify.xbrl_source_lines(METRICS["eps_diluted.quarter"])
    assert "us-gaap:EarningsPerShareDiluted | 2026-03-29 to 2026-06-27 | 10-Q filed 2026-07-31 | 2.02 USD/shares" in eps
