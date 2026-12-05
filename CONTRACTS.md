# Advisor Stock Briefing — contracts & file ownership

Input: a US ticker. Output: a cited briefing for a wealth advisor. **No buy/sell/hold advice.**

## File ownership (stay inside your files)

| Owner | Files | Notes |
|---|---|---|
| **Lead** | `app/schema.py`, `contracts/**`, `fixtures/**`, `CONTRACTS.md`, `.gitignore`, `.env*` | Schema changes need user approval — report, don't edit. |
| **Backend** | `app/**` except `app/schema.py`; `briefing/` (move into `app/`, then delete `briefing/`); `requirements.txt` | Data fetch, LLM, verifier, guardrail, pipeline, FastAPI. |
| **Frontend** | `static/**` | React + HTML/CSS. No Streamlit. No npm build step required to run. |
| **Validation** | `tests/**` | Writes tests, reports bugs. Never edits app code, never weakens tests to pass. |

Everyone: read-only on files you don't own. Never print or log API keys (`GEMINI_API_KEY` / `GOOGLE_API_KEY`).

## API (defined in `app/schema.py`, sample in `contracts/sample_briefing.json`, JSON Schema in `contracts/briefing.schema.json`)

- `GET /api/briefing/{ticker}` → 200 `BriefingResponse`; errors → `ErrorResponse`:
  `invalid_ticker` 400 (not `^[A-Za-z]{1,5}([.-][A-Za-z]{1,2})?$`), `unknown_ticker` 404, `upstream_error` 502, `internal_error` 500.
- `GET /api/health` → `{"status": "ok"}`
- `GET /` → `static/index.html`; `/static/*` → files in `static/`.
- Run: `.venv/bin/uvicorn app.main:app --port 8000`

## Backend module interfaces (pinned — validation tests import these)

```python
# app/sec.py, app/quote.py, app/filings.py, app/financials.py  -- moved from briefing/, same public functions
app.sec.resolve_ticker(ticker) -> dict            # raises app.sec.SecError if unknown
app.filings.normalize(text) -> str                # canonical text form (NFKC, curly quotes->straight, dashes->'-', whitespace collapsed per line)
app.financials.latest_with_prior(facts, kind) -> (cur, prior|None) | None
app.financials.pct_change(cur, prior) -> float | None
app.data.build_bundle(ticker) -> dict             # bundle format = fixtures/aapl_bundle.json

# app/verify.py
def check_quote(quote: str, source_text: str) -> bool
    # True iff normalized quote (>= 15 chars after normalize) is a substring of normalized source_text,
    # comparing with all whitespace runs collapsed to one space; case-sensitive. Empty/short quote -> False.
def extract_numbers(text: str) -> list[float]
    # Numbers in a claim, scaled to base units: "$478.83B" / "$478.83 billion" -> 478.83e9; "$1.2 trillion" -> 1.2e12;
    # "$90 million"/"$90M" -> 9e7; "15.06%" -> 15.06; "$2.02" -> 2.02; "1,234" -> 1234.
    # Ignored: 4-digit years 1900-2100 with no unit; ordinals/periods like "Q3", "fiscal 2026", "Item 1A"; dates YYYY-MM-DD.
def check_numbers(claim_text: str, quotes: list[str], financials: list[FinancialMetric]) -> Literal["pass","fail","not_applicable"]
    # not_applicable if claim has no numbers. pass iff EVERY claim number matches either
    #  (a) a number extracted from one of the cited quotes (same scaling), or
    #  (b) a financials value: current.value, prior_year.value, change, change_pct
    # within relative tolerance 0.5% (allows "$478.8B" for 478,834,000,000) . Otherwise fail.
def xbrl_source_lines(metric: FinancialMetric) -> list[str]
    # canonical text of an xbrl_fact source: one line per period, exactly
    # f"{concept} | {start} to {end} | {form} filed {filed} | {value} {unit}"  (value as int if integral)
def verify_claims(claims: list[dict], source_texts: dict[str, str], financials: list[FinancialMetric], llm) -> list[Claim]
    # claims: [{"id","section","text","origin","citations":[{"source_id","quote"}]}]; url filled from sources by pipeline.
    # status == "verified" iff quote_check=="pass" AND number_check!="fail" AND llm_check=="supported". Else "needs_review".
    # Unknown source_id -> quote_check fail. LLM failure -> llm_check "skipped" -> needs_review (never silently verified).

# app/guardrail.py
def contains_advice(text: str) -> bool
def apply_guardrail(claims: list[dict]) -> tuple[list[dict], Guardrail]   # drops advice claims, counts them
    # MUST flag: "Investors should buy AAPL", "We recommend selling the stock", "AAPL is a strong buy",
    #   "a price target of $250", "Consider adding to your position", "We rate the shares Overweight",
    #   "now is a good time to sell", "hold the stock".
    # MUST NOT flag: "Apple sells iPhones, Macs and services.", "The Company repurchased $90B of its shares.",
    #   "Total net sales increased 15%.", "Customers may delay purchases.", "shareholders of record", "held-to-maturity securities".

# app/llm.py
class LLMClient(Protocol):
    name: str                                                    # model name, goes into Models
    def generate_json(self, prompt: str) -> dict: ...            # raises on failure
def default_clients() -> tuple[LLMClient, LLMClient] | None      # (summary, verifier); None if no API key
    # key from GEMINI_API_KEY, else GOOGLE_API_KEY. summary model: GEMINI_CHAT_MODEL;
    # verifier model: GEMINI_VERIFIER_MODEL, default GEMINI_CHAT_MODEL.

# app/pipeline.py
def build_briefing_from_bundle(bundle: dict, summary_llm: LLMClient | None, verifier_llm: LLMClient | None) -> BriefingResponse
    # Pure given its inputs (no network) -> what tests use with fake LLMs and fixtures/aapl_bundle.json.
def build_briefing(ticker: str) -> BriefingResponse   # build_bundle + default_clients + the above

# app/main.py
app: FastAPI
```

## Pipeline rules

1. Financial claims are `origin="computed"`: text generated in code from `FinancialMetric`, citations quote the
   `xbrl_source_lines`. LLM never writes numbers for these.
2. LLM summary (`origin="llm"`) covers `management_discussion` and `risks` only, from filing sections.
   LLM returns `{"claims":[{"section","text","citations":[{"source_id","quote"}]}]}`; code assigns ids and copies URLs
   from `Source` (never from the LLM). Prompt forbids advice; guardrail still runs on output.
3. Second LLM call (verifier) receives each claim + its cited quotes, returns
   `{"results":[{"claim_id","verdict":"supported|unsupported|unclear","reason"}]}`. Computed claims also go through it.
4. Missing data never crashes the briefing: quote failure → `quote=null` + `missing_data["quote"]`; no prior year →
   `prior_year=null` + `missing_data[f"{id}.prior_year"]`; section not found → `missing_data["10-Q:mdna"]` etc.;
   truncated section → `missing_data` + `Source.truncated`; no API key / LLM error → only computed claims,
   `models.summary=None`, `missing_data["llm_summary"]`, those claims `llm_check="skipped"` → needs_review.
5. `verification_summary` counts must equal claim statuses. Every `Citation.source_id` must exist in `sources`.
6. `disclaimer` is always present.
