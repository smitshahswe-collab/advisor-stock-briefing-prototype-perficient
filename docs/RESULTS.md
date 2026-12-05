# Prototype results (Dec 5, 2026)

## Accuracy eval: `scripts/eval.py`
Live briefings for AAPL, MSFT, JPM, AMZN, BRK-B using `gemini-3.1-flash-lite` for both the summary and the verifier.

| Measure | Result |
|---|---|
| Claims auto-verified | 58 of 62 (94%) |
| Quote failures (quote not found in source) | 0 |
| Number failures (figure not found in source) | 1 |
| Advice statements shown (buy/sell/hold) | 0 |
| Time per briefing | 9.5–72 s, median ~27 s |

## UI test: 50 largest US companies
Real Chrome (Playwright). Each briefing was loaded at desktop width (1440 px) and mobile width (390 px), with all sections expanded.
Each page was checked for horizontal page scroll, text escaping cards, clipped values, and console errors.

**Result: all 50 passed at both widths.**

Tickers: AAPL MSFT NVDA GOOGL AMZN META BRK-B AVGO TSLA LLY JPM V WMT XOM UNH MA ORCL COST HD PG JNJ NFLX ABBV BAC KO CRM CVX MRK AMD PEP TMO ADBE CSCO WFC LIN MCD ACN ABT IBM GE DIS PM INTU CAT QCOM TXN VZ AMGN NOW ISRG

## Known limitations
- Foreign filers (20-F, for example TSM), funds and ETFs: no US-GAAP XBRL financials. The UI explains why.
- Some companies don't report a metric in every period (for example, no diluted EPS for BRK-B). Those rows show "Not reported" and are never guessed.
