"""API contract for Advisor Stock Briefing. OWNER: lead. Do not change without lead/user approval.

GET /api/briefing/{ticker}  -> 200 BriefingResponse | 4xx/5xx ErrorResponse
GET /api/health             -> {"status": "ok"}
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

DISCLAIMER = (
    "For informational purposes only. This briefing summarizes public SEC filings and market data; "
    "it is not investment advice and contains no buy, sell, or hold recommendation."
)
NO_ADVICE_POLICY = "No buy/sell/hold recommendations, price targets, or allocation advice."


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Company(_Model):
    ticker: str                      # normalized, e.g. "AAPL", "BRK-B"
    name: str
    cik: str = Field(pattern=r"^\d{10}$")
    source_url: str                  # company_tickers.json


class Quote(_Model):
    price: float
    currency: str = "USD"
    previous_close: float | None
    change: float | None
    change_pct: float | None         # percent units: 1.5 means +1.5%
    as_of: str                       # ISO-8601 timestamp of the price bar itself
    fetched_at: str                  # ISO-8601 UTC time we fetched it
    price_basis: str                 # "last 1-minute bar" | "daily close"
    label: str                       # always includes "may be delayed"
    source_url: str


class PeriodValue(_Model):
    value: float                     # raw units: USD, or USD/share for EPS
    start: str                       # YYYY-MM-DD
    end: str
    # SEC "fy"/"fp" of the filing that REPORTED this value (a prior-year comparative in the FY2026 10-K
    # has fiscal_year=2026). Use start/end to describe the period, not these.
    fiscal_year: int | None
    fiscal_period: str | None        # "FY", "Q1".."Q3"
    form: str                        # 10-K, 10-Q, or /A
    filed: str
    accession: str
    filing_url: str                  # EDGAR filing index


MetricName = Literal["revenue", "net_income", "eps_diluted"]


class FinancialMetric(_Model):
    id: str                          # f"{metric}.{period_kind}", e.g. "revenue.annual"
    metric: MetricName
    label: str                       # "Revenue", "Net income", "Diluted EPS"
    period_kind: Literal["annual", "quarter"]
    concept: str                     # e.g. "us-gaap:NetIncomeLoss"
    unit: Literal["USD", "USD/shares"]
    current: PeriodValue
    prior_year: PeriodValue | None   # same period one year earlier; None if not found
    change: float | None             # current - prior, computed in code
    change_pct: float | None         # percent units, computed in code; None if prior missing/zero
    source_id: str                   # Source.id of the XBRL source, e.g. "xbrl:revenue.annual"


class Source(_Model):
    id: str                          # "10-K:risk_factors", "10-Q:mdna", "xbrl:revenue.annual", "quote", "ticker_map"
    kind: Literal["filing_section", "xbrl_fact", "market_quote", "ticker_map"]
    title: str                       # human label, e.g. "Form 10-K (filed 2026-11-03) - Item 1A Risk Factors"
    url: str
    form: str | None = None
    section: Literal["risk_factors", "mdna"] | None = None
    filing_date: str | None = None
    period_of_report: str | None = None
    truncated: bool = False          # section text was cut at the LLM input cap


class Citation(_Model):
    source_id: str                   # must reference Source.id in the same response
    url: str                         # copied from the Source by code, never taken from the LLM
    quote: str                       # exact text expected to appear in the source


class Verification(_Model):
    status: Literal["verified", "needs_review"]
    quote_check: Literal["pass", "fail"]                        # every citation quote found in its source
    number_check: Literal["pass", "fail", "not_applicable"]     # every number in the claim traced to quote/financials
    llm_check: Literal["supported", "unsupported", "unclear", "skipped"]  # second-LLM judgement
    notes: list[str] = []            # human-readable reasons for any non-pass


ClaimSection = Literal["financial_performance", "management_discussion", "risks"]


class Claim(_Model):
    id: str                          # "c1", "c2", ...
    section: ClaimSection
    text: str
    origin: Literal["computed", "llm"]   # computed = generated in code from XBRL; llm = summary model
    citations: list[Citation] = Field(min_length=1)
    verification: Verification


class VerificationSummary(_Model):
    verified: int
    needs_review: int


class Guardrail(_Model):
    policy: str = NO_ADVICE_POLICY
    blocked_claims: int              # claims removed for containing advice
    notes: list[str] = []


class MissingItem(_Model):
    field: str                       # "quote", "10-Q:mdna", "eps_diluted.quarter.prior_year", "llm_summary", ...
    reason: str


class Models(_Model):
    summary: str | None              # model name used, or None if the LLM step did not run
    verifier: str | None


class BriefingResponse(_Model):
    schema_version: str = SCHEMA_VERSION
    ticker: str
    company: Company
    generated_at: str                # ISO-8601 UTC
    disclaimer: str = DISCLAIMER
    quote: Quote | None
    financials: list[FinancialMetric]
    claims: list[Claim]
    sources: list[Source]
    verification_summary: VerificationSummary
    guardrail: Guardrail
    missing_data: list[MissingItem]
    models: Models


class ErrorDetail(_Model):
    code: Literal["invalid_ticker", "unknown_ticker", "upstream_error", "internal_error"]
    message: str


class ErrorResponse(_Model):
    error: ErrorDetail
