"""Regression tests: annual figures from 10-K only, ETF/no-XBRL filers, unreported metrics, daily AI cap."""
from app import financials, main, sec
from app.financials import latest_with_prior


def fact(start, end, val, filed="2026-01-01", form="10-Q"):
    return {"start": start, "end": end, "val": val, "filed": filed, "form": form, "accn": "0000000000-26-000001"}


def test_annual_ignores_ttm_values_tagged_in_10q():
    # AMZN-style: a 10-Q tags a trailing-twelve-month value with a ~365-day period ending after the last 10-K.
    facts = [
        fact("2025-10-01", "2026-09-30", 999, form="10-Q"),
        fact("2025-01-01", "2025-12-31", 700, form="10-K"),
        fact("2024-01-01", "2024-12-31", 600, form="10-K"),
    ]
    cur, prior = latest_with_prior(facts, "annual")
    assert (cur["val"], cur["form"], prior["val"]) == (700, "10-K", 600)


def test_quarter_still_uses_10q():
    cur, _ = latest_with_prior([fact("2026-07-01", "2026-09-30", 5, form="10-Q")], "quarter")
    assert cur["val"] == 5


def test_no_company_facts_is_a_note_not_an_error(monkeypatch):
    def boom(url):
        raise sec.NotFoundError("SEC returned 404")
    monkeypatch.setattr(sec, "get_json", boom)
    out = financials.get_financials("0000884394")
    assert out["metrics"] == {} and "funds, ETFs" in out["notes"][0]


def test_unreported_metric_is_noted(monkeypatch):
    usd = [fact("2025-01-01", "2025-12-31", 10, form="10-K"), fact("2024-01-01", "2024-12-31", 9, form="10-K")]
    gaap = {"Revenues": {"units": {"USD": usd}}, "NetIncomeLoss": {"units": {"USD": usd}}}
    monkeypatch.setattr(sec, "get_json", lambda url: {"facts": {"us-gaap": gaap}})
    out = financials.get_financials("0001067983")
    assert set(out["metrics"]) == {"revenue", "net_income"}
    assert [n for n in out["notes"] if n.startswith("eps_diluted: not reported")]
    assert "revenue/quarter: no 10-Q (quarterly report) value tagged in SEC XBRL" in out["notes"]


def test_daily_ai_cap(monkeypatch):
    monkeypatch.setattr(main, "AI_BRIEFINGS_PER_DAY", 2)
    monkeypatch.setattr(main, "_ai_used", {})
    assert [main._take_ai_slot() for _ in range(3)] == [True, True, False]
    monkeypatch.setattr(main, "AI_BRIEFINGS_PER_DAY", 0)
    assert main._take_ai_slot()
