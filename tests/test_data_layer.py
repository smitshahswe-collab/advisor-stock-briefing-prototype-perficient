from app.filings import extract_section, normalize
from app.financials import latest_with_prior, pct_change


def fact(start, end, val, filed="2026-01-01", form="10-Q"):
    return {"start": start, "end": end, "val": val, "filed": filed, "form": form, "accn": "x"}


def test_quarter_ignores_ytd_and_matches_prior_year():
    facts = [
        fact("2026-07-01", "2026-09-30", 100),            # Q3 FY26
        fact("2026-01-01", "2026-09-30", 290),            # 9-month YTD: must be ignored
        fact("2026-04-01", "2026-06-30", 95),             # Q2 FY26
        fact("2025-07-01", "2025-09-30", 80),             # Q3 FY25 (prior-year match)
    ]
    cur, prior = latest_with_prior(facts, "quarter")
    assert (cur["val"], prior["val"]) == (100, 80)


def test_restatement_wins_and_8k_ignored():
    facts = [
        fact("2025-01-01", "2025-12-31", 500, filed="2026-02-01", form="10-K"),
        fact("2025-01-01", "2025-12-31", 510, filed="2027-02-01", form="10-K"),  # restated later
        fact("2025-01-01", "2025-12-31", 999, filed="2027-03-01", form="8-K"),
        fact("2024-01-01", "2024-12-31", 400, form="10-K"),
    ]
    cur, prior = latest_with_prior(facts, "annual")
    assert (cur["val"], prior["val"]) == (510, 400)


def test_52_53_week_years_still_match():
    facts = [fact("2025-09-28", "2026-09-26", 10, form="10-K"),
             fact("2024-09-29", "2025-09-27", 8, form="10-K")]
    assert latest_with_prior(facts, "annual")[1]["val"] == 8


def test_no_prior_and_pct_edge_cases():
    assert latest_with_prior([fact("2026-07-01", "2026-09-30", 1)], "quarter")[1] is None
    assert pct_change(5, None) is None and pct_change(5, 0) is None
    assert pct_change(-5, -10) == 50.0  # loss narrowed -> positive change


def test_extract_skips_toc_and_cross_refs():
    body = "risk text. " * 300
    text = normalize(
        "Item 1A.\nRisk Factors\n5\nItem 1B.\nUnresolved\n"           # table of contents
        "See Part I, Item 1A Risk Factors for more.\n"                 # mid-sentence cross-ref
        f"Item 1A. Risk Factors\n{body}\nItem 1B. Unresolved Staff Comments\nNone.")
    sect = extract_section(text, r"item[\s\.]*1a[\s\.]*risk\s+factors", r"item[\s\.]*1b\b")
    assert sect.startswith("Item 1A. Risk Factors\nrisk text.") and "Unresolved" not in sect


def test_normalize_quotes_dashes_nbsp():
    assert normalize("Apple’s  “net sales” — up") == "Apple's \"net sales\" - up"
