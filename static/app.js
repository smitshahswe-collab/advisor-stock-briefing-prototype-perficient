import React, { useState, useEffect } from "https://esm.sh/react@18.2.0";
import { createRoot } from "https://esm.sh/react-dom@18.2.0/client";
import htm from "https://esm.sh/htm@3.1.1";

const html = htm.bind(React.createElement);

const DEFAULT_DISCLAIMER =
  "For informational purposes only. This briefing summarizes public SEC filings and market data; it is not investment advice and contains no buy, sell, or hold recommendation.";
const SECTIONS = [
  ["financial_performance", "Financial performance", "Computed in code from SEC XBRL company facts"],
  ["management_discussion", "Management discussion", "AI summary of MD&A, quoted from the filing"],
  ["risks", "Risk factors", "AI summary of Item 1A, quoted from the filing"],
];
const CHECKS = [
  ["quote_check", "Quote"],
  ["number_check", "Numbers"],
  ["llm_check", "AI review"],
];
const CHECK_TEXT = {
  pass: "pass", fail: "fail", not_applicable: "n/a", supported: "supported",
  unsupported: "unsupported", unclear: "unclear", skipped: "skipped",
};
const CHECK_OK = new Set(["pass", "not_applicable", "supported"]);
const KIND_LABEL = { filing_section: "Filing", xbrl_fact: "XBRL", market_quote: "Market", ticker_map: "Reference" };
const ERRORS = {
  invalid_ticker: ["That doesn't look like a ticker", "Use 1–5 letters, optionally with a class suffix (e.g. BRK-B)."],
  unknown_ticker: ["Ticker not found", "Only US companies that file with the SEC are supported."],
  upstream_error: ["A data provider didn't respond", "SEC EDGAR or the market data service is unavailable. Try again in a moment."],
  internal_error: ["Something went wrong", "The briefing could not be generated."],
  network: ["Can't reach the briefing service", "Check that the server is running (./run.sh), or load the sample briefing."],
};

// ---------- formatting (display only; all values come from the API) ----------
const fmtDate = (d) =>
  d ? new Date(d + "T00:00:00").toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }) : "—";
const fmtTs = (s) => {
  if (!s) return "—";
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
};
function fmtVal(v, unit) {
  if (v == null) return "—";
  const s = v < 0 ? "−" : "", a = Math.abs(v);
  if (unit === "USD/shares") return `${s}$${a.toFixed(2)}`;
  if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(2)}T`;
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(1)}M`;
  return `${s}$${a.toLocaleString("en-US")}`;
}
const fmtChange = (v, unit) => (v == null ? "—" : (v > 0 ? "+" : "") + fmtVal(v, unit));
const fmtPct = (p) => (p == null ? "—" : `${p > 0 ? "+" : p < 0 ? "−" : ""}${Math.abs(p).toFixed(2)}%`);
const dir = (v) => (v == null || v === 0 ? "flat" : v > 0 ? "up" : "down");
const arrow = (v) => (v > 0 ? "▲" : v < 0 ? "▼" : "");
// Let long XBRL identifiers (camelCase, colons, slashes) wrap at word boundaries instead of overflowing.
const soft = (t) => (t == null ? "" : String(t).replace(/([a-z])([A-Z])|([:/_])/g, (m, a, b, c) => (c ? c + "\u200b" : a + "\u200b" + b)));
const ext = { target: "_blank", rel: "noopener noreferrer" };

// ---------- small pieces ----------
function Badge({ status }) {
  const ok = status === "verified";
  return html`<span className=${"badge " + (ok ? "ok" : "warn")}>
    <span aria-hidden="true">${ok ? "✓" : "!"}</span>${ok ? "Verified" : "Needs review"}</span>`;
}

function Delta({ value, pct, unit, compact }) {
  if (value == null && pct == null) return html`<span className="delta flat">—</span>`;
  const d = dir(pct ?? value);
  return html`<span className=${"delta " + d}>
    <span aria-hidden="true">${arrow(pct ?? value)} </span>${compact ? fmtPct(pct) : `${fmtChange(value, unit)} (${fmtPct(pct)})`}
  </span>`;
}

function Disclaimer({ text, variant }) {
  return html`<p className=${"disclaimer " + (variant || "")} role="note"><strong>Not investment advice.</strong> ${text}</p>`;
}

// ---------- briefing sections ----------
function QuoteHeader({ data }) {
  const c = data.company, q = data.quote;
  return html`<section className="hero" aria-labelledby="h-company">
    <div className="hero-id">
      <p className="eyebrow">Company briefing</p>
      <h1 id="h-company">${c.name}</h1>
      <p className="hero-meta">
        <span className="chip">${data.ticker}</span>
        <span>CIK ${c.cik}</span>
        <span aria-hidden="true">·</span>
        <span>Generated ${fmtTs(data.generated_at)}</span>
      </p>
    </div>
    ${q
      ? html`<div className="hero-quote" aria-label="Market quote">
          <div className="price-row">
            <span className="price">${q.currency === "USD" ? "$" : ""}${q.price.toFixed(2)}</span>
            ${q.change != null && html`<${Delta} value=${q.change} pct=${q.change_pct} unit="USD/shares" />`}
          </div>
          <p className="quote-meta">
            As of ${fmtTs(q.as_of)} · ${q.price_basis}${q.previous_close != null ? ` · Prev. close $${q.previous_close.toFixed(2)}` : ""}
          </p>
          <p className="delayed"><span aria-hidden="true">◷</span> ${q.label}
            <a href=${q.source_url} ...${ext}>Source<span className="sr"> (opens in new tab)</span></a></p>
        </div>`
      : html`<div className="hero-quote unavailable"><p className="price muted-price">Quote unavailable</p>
          <p className="quote-meta">Market data could not be retrieved; SEC data below is unaffected.</p></div>`}
  </section>`;
}

function SummaryCards({ data }) {
  const byId = Object.fromEntries(data.financials.map((m) => [m.id, m]));
  const s = data.verification_summary;
  const total = s.verified + s.needs_review;
  // Prefer the fiscal-year value; fall back to the latest quarter (real data only, labelled as such).
  const metricCard = (metric, title) => {
    const m = byId[`${metric}.annual`] || byId[`${metric}.quarter`];
    if (!m) return html`<div className="card stat"><p className="stat-label">${title}</p>
      <p className="stat-value muted-price">Not reported</p><p className="stat-sub">See Data coverage for details</p></div>`;
    const period = `${m.period_kind === "annual" ? "Fiscal year" : "Quarter"} ended ${fmtDate(m.current.end)}`;
    return html`<div className="card stat">
      <p className="stat-label">${title}<span className="stat-kind">${m.period_kind === "annual" ? "FY" : "Qtr"}</span></p>
      <p className="stat-value">${fmtVal(m.current.value, m.unit)}</p>
      <p className="stat-sub">${m.change_pct != null
        ? html`<span><${Delta} pct=${m.change_pct} compact /> vs. prior year</span>`
        : html`<span>No prior-year comparison</span>`}</p>
      <p className="stat-sub">${period}</p>
    </div>`;
  };
  return html`<section className="stats" aria-label="Summary">
    ${metricCard("revenue", "Revenue")}
    ${metricCard("net_income", "Net income")}
    ${metricCard("eps_diluted", "Diluted EPS")}
    <div className="card stat">
      <p className="stat-label">Claim verification</p>
      <p className="stat-value">${total ? s.verified : "—"}${total ? html`<span className="of"> / ${total}</span>` : ""}</p>
      <div className="meter" role="img" aria-label=${`${s.verified} of ${total} claims verified`}>
        <span style=${{ width: total ? `${(s.verified / total) * 100}%` : "0%" }}></span>
      </div>
      <p className="stat-sub">${total
        ? html`<span><span className="ok-text">✓ ${s.verified} verified</span> · <span className="warn-text">! ${s.needs_review} needs review</span></span>`
        : html`<span>No claims to verify</span>`}</p>
    </div>
  </section>`;
}

function PeriodCell({ p, unit }) {
  if (!p) return html`<span className="na">Not available</span>`;
  return html`<span className="val">${fmtVal(p.value, unit)}</span>
    <span className="period">${fmtDate(p.start)} – ${fmtDate(p.end)}</span>`;
}

const METRIC_LABELS = [["revenue", "Revenue"], ["net_income", "Net income"], ["eps_diluted", "Diluted EPS"]];

function Financials({ items }) {
  const groups = [["annual", "Fiscal year"], ["quarter", "Latest reported quarter"]];
  if (!items.length) return html`<section className="card" aria-labelledby="h-fin">
    <div className="card-head"><div><h2 id="h-fin">Key financials</h2></div></div>
    <div className="empty-block"><p><strong>No US-GAAP financials were found in SEC XBRL for this company.</strong></p>
      <p className="muted">Foreign filers (20-F / IFRS), funds and ETFs usually don't report these facts. See Data coverage.</p></div>
  </section>`;
  return html`<section className="card" aria-labelledby="h-fin">
    <div className="card-head">
      <div><h2 id="h-fin">Key financials</h2>
        <p className="sub">Same period one year earlier; changes computed in code from SEC XBRL.</p></div>
    </div>
    <div className="tablewrap" tabIndex="0" aria-label="Key financials table">
      <table className="fin">
        <thead><tr>
          <th scope="col">Metric</th><th scope="col" className="r">Current</th><th scope="col" className="r">Prior year</th>
          <th scope="col" className="r">Change</th><th scope="col" className="r">Change %</th><th scope="col" className="r">Filing</th>
        </tr></thead>
        ${groups.map(([kind, label]) => {
          const rows = items.filter((m) => m.period_kind === kind);
          const absent = METRIC_LABELS.filter(([id]) => !rows.some((m) => m.metric === id));
          return html`<tbody key=${kind}>
            <tr className="group"><th colSpan="6" scope="colgroup">${label}</th></tr>
            ${rows.map((m) => html`<tr key=${m.id}>
              <th scope="row" title=${m.concept}>${m.label}<span className="concept">${soft(m.concept.replace(/^us-gaap:/, ""))}</span></th>
              <td className="r"><${PeriodCell} p=${m.current} unit=${m.unit} /></td>
              <td className="r"><${PeriodCell} p=${m.prior_year} unit=${m.unit} /></td>
              <td className=${"r num " + dir(m.change)}>${fmtChange(m.change, m.unit)}</td>
              <td className="r"><${Delta} pct=${m.change_pct} compact /></td>
              <td className="r"><a href=${m.current.filing_url} ...${ext} className="filing">${m.current.form}
                <span className="sr"> filing for ${m.label}, ${m.period_kind} (opens in new tab)</span><span aria-hidden="true"> ↗</span></a></td>
            </tr>`)}
            ${absent.map(([id, label]) => html`<tr key=${id} className="absent">
              <th scope="row">${label}</th>
              <td colSpan="5"><span className="na">Not reported for this period — see Data coverage</span></td>
            </tr>`)}
          </tbody>`;
        })}
      </table>
    </div>
  </section>`;
}

function ClaimCard({ c, sources }) {
  const v = c.verification;
  const warn = v.status !== "verified";
  return html`<li className=${"claim " + (warn ? "is-warn" : "is-ok")}>
    <div className="claim-head">
      <${Badge} status=${v.status} />
      <span className="origin">${c.origin === "computed" ? "Computed from XBRL" : "AI summary"}</span>
    </div>
    <p className="claim-text">${c.text}</p>
    <ul className="checks" aria-label="Verification checks">
      ${CHECKS.map(([k, label]) => {
        const ok = CHECK_OK.has(v[k]);
        return html`<li key=${k} className=${ok ? "ok" : "bad"}>
          <span aria-hidden="true">${ok ? "✓" : "✕"}</span> ${label}: ${CHECK_TEXT[v[k]] || v[k]}</li>`;
      })}
    </ul>
    ${v.notes.length > 0 && html`<div className="notes" role="note">
      ${v.notes.map((n, i) => html`<p key=${i}>${soft(n)}</p>`)}</div>`}
    <details className="sources">
      <summary>Sources <span className="count">${c.citations.length}</span></summary>
      ${c.citations.map((ci, i) => {
        const src = sources[ci.source_id];
        const xbrl = src?.kind === "xbrl_fact";
        return html`<figure className="cite" key=${i}>
          <blockquote className=${xbrl ? "mono" : ""}>${ci.quote}</blockquote>
          <figcaption>
            <span className="kind">${KIND_LABEL[src?.kind] || "Source"}</span>
            <a href=${ci.url} ...${ext}>${src ? src.title : ci.source_id}<span className="sr"> (opens in new tab)</span></a>
          </figcaption>
        </figure>`;
      })}
    </details>
  </li>`;
}

function Claims({ claims, sources, missing }) {
  const [filter, setFilter] = useState("all");
  const nReview = claims.filter((c) => c.verification.status !== "verified").length;
  const shown = filter === "review" ? claims.filter((c) => c.verification.status !== "verified") : claims;
  return html`<section aria-labelledby="h-claims" className="claims-wrap">
    <div className="claims-bar">
      <h2 id="h-claims">Briefing</h2>
      <div className="seg" role="group" aria-label="Filter claims">
        <button type="button" aria-pressed=${filter === "all"} onClick=${() => setFilter("all")}>All <span>${claims.length}</span></button>
        <button type="button" aria-pressed=${filter === "review"} onClick=${() => setFilter("review")}>Needs review <span>${nReview}</span></button>
      </div>
    </div>
    ${SECTIONS.map(([key, title, sub]) => {
      const list = shown.filter((c) => c.section === key);
      if (!list.length) return null;
      return html`<div className="card" key=${key}>
        <div className="card-head"><div><h3>${title}</h3><p className="sub">${sub}</p></div></div>
        <ul className="claims">${list.map((c) => html`<${ClaimCard} key=${c.id} c=${c} sources=${sources} />`)}</ul>
      </div>`;
    })}
    ${shown.length === 0 && html`<div className="card empty"><p>${filter === "review" ? "No claims need review." : "No claims were produced."}</p>
      ${filter !== "review" && missing.filter((m) => m.field.startsWith("llm")).map((m, i) => html`<p className="muted" key=${i}>${m.reason}</p>`)}</div>`}
  </section>`;
}

function Sidebar({ data }) {
  const g = data.guardrail;
  return html`<aside className="side" aria-label="Briefing details">
    <section className="card">
      <h3>Data coverage</h3>
      ${data.missing_data.length === 0
        ? html`<p className="ok-text">✓ All expected data retrieved.</p>`
        : html`<ul className="missing">${data.missing_data.map((m, i) => html`<li key=${i}>
            <span className="field">${soft(m.field)}</span><span>${soft(m.reason)}</span></li>`)}</ul>`}
    </section>
    <section className="card">
      <h3>Advice guardrail</h3>
      <p className="policy">${g.policy}</p>
      <p className="guard-count"><strong>${g.blocked_claims}</strong> claim${g.blocked_claims === 1 ? "" : "s"} removed</p>
      ${g.notes.length > 0 && html`<ul className="plain">${g.notes.map((n, i) => html`<li key=${i}>${n}</li>`)}</ul>`}
    </section>
    <section className="card">
      <details className="all-sources">
        <summary><h3>All sources <span className="count">${data.sources.length}</span></h3></summary>
        <ul className="srclist">${data.sources.map((s) => html`<li key=${s.id}>
          <span className="kind">${KIND_LABEL[s.kind] || s.kind}</span>
          <a href=${s.url} ...${ext}>${s.title}<span className="sr"> (opens in new tab)</span></a>
          ${s.truncated && html`<span className="trunc">truncated</span>`}
        </li>`)}</ul>
      </details>
    </section>
    <section className="card models">
      <h3>Models</h3>
      <dl><dt>Summary</dt><dd>${data.models.summary || "not run"}</dd>
        <dt>Verifier</dt><dd>${data.models.verifier || "not run"}</dd></dl>
    </section>
  </aside>`;
}

function Briefing({ data }) {
  const sources = Object.fromEntries(data.sources.map((s) => [s.id, s]));
  return html`<article className="briefing">
    <${QuoteHeader} data=${data} />
    <${Disclaimer} text=${data.disclaimer} variant="top" />
    ${data.missing_data.filter((m) => m.field === "llm_summary" || (m.field === "llm_verifier" && data.claims.length > 0)).map((m) => html`
      <p className="alert" role="status" key=${m.field}><span aria-hidden="true">!</span>
        <strong>${m.field === "llm_summary" ? "AI summary not generated." : "AI verifier did not run."}</strong> ${m.reason}</p>`)}
    <${SummaryCards} data=${data} />
    <div className="layout">
      <div className="main-col">
        <${Financials} items=${data.financials} />
        <${Claims} claims=${data.claims} sources=${sources} missing=${data.missing_data} />
      </div>
      <${Sidebar} data=${data} />
    </div>
  </article>`;
}

// ---------- loading / error / welcome ----------
const STEPS = ["Resolving ticker with the SEC", "Fetching filings, XBRL facts and quote", "Summarizing filings with AI", "Verifying every claim against its source"];

function Skeleton() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, STEPS.length - 1)), 3500);
    return () => clearInterval(t);
  }, []);
  return html`<div className="briefing" aria-busy="true">
    <div className="status" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true"></span>
      <span><strong>${STEPS[i]}…</strong> <span className="muted">Usually 10–30 seconds.</span></span>
    </div>
    <div className="hero sk-hero" aria-hidden="true">
      <div><div className="sk w30"></div><div className="sk h40 w60"></div><div className="sk w40"></div></div>
      <div className="sk-quote"><div className="sk h40 w50"></div><div className="sk w70"></div></div>
    </div>
    <div className="stats" aria-hidden="true">${[0, 1, 2, 3].map((k) => html`<div className="card stat" key=${k}>
      <div className="sk w50"></div><div className="sk h28 w60"></div><div className="sk w70"></div></div>`)}</div>
    <div className="layout" aria-hidden="true">
      <div className="main-col"><div className="card">${[0, 1, 2, 3, 4, 5].map((k) => html`<div className="sk-row" key=${k}>
        <div className="sk w30"></div><div className="sk w15"></div><div className="sk w15"></div><div className="sk w15"></div></div>`)}</div>
        <div className="card">${[0, 1, 2].map((k) => html`<div className="sk-claim" key=${k}>
          <div className="sk w15"></div><div className="sk w90"></div><div className="sk w70"></div></div>`)}</div></div>
      <div className="side"><div className="card"><div className="sk w50"></div><div className="sk w90"></div><div className="sk w70"></div></div></div>
    </div>
  </div>`;
}

function ErrorState({ code, message, onRetry, onSample }) {
  const [title, hint] = ERRORS[code] || ERRORS.internal_error;
  return html`<div className="card error-state" role="alert">
    <div className="err-icon" aria-hidden="true">!</div>
    <div>
      <h2>${title}</h2>
      ${message && html`<p className="err-msg">${message}</p>`}
      <p className="muted">${hint}</p>
      <div className="actions">
        ${onRetry && html`<button type="button" className="btn" onClick=${onRetry}>Try again</button>`}
        <button type="button" className="btn ghost" onClick=${onSample}>View sample briefing</button>
      </div>
    </div>
  </div>`;
}

function Welcome({ onPick }) {
  return html`<section className="welcome">
    <div className="card welcome-card">
      <h1>Prepare for your next client conversation</h1>
      <p className="lead">Enter a US ticker to get a briefing built from the company's latest SEC filings: key financials,
        management discussion and risk factors — every statement quoted from its source and independently checked.</p>
      <div className="examples">Try: ${["AAPL", "MSFT", "JPM"].map((t) => html`<button type="button" key=${t} className="chip-btn" onClick=${() => onPick(t)}>${t}</button>`)}</div>
      <ol className="how">
        <li><strong>Sourced</strong><span>SEC EDGAR filings, XBRL facts, and a delayed market quote.</span></li>
        <li><strong>Cited</strong><span>Each claim carries an exact quote and a link to the filing.</span></li>
        <li><strong>Verified</strong><span>Code checks quotes and numbers; a second AI review checks support.</span></li>
      </ol>
    </div>
    <${Disclaimer} text=${DEFAULT_DISCLAIMER} />
  </section>`;
}

// ---------- app ----------
function App() {
  const params = new URLSearchParams(location.search);
  const [ticker, setTicker] = useState((params.get("ticker") || "").toUpperCase());
  const [state, setState] = useState({ phase: "idle" });
  const [last, setLast] = useState(null);

  async function load(url) {
    setLast(url);
    setState({ phase: "loading" });
    let r;
    try {
      r = await fetch(url);
    } catch {
      return setState({ phase: "error", code: "network" });
    }
    const body = await r.json().catch(() => null);
    if (!r.ok || !body) {
      return setState({ phase: "error", code: body?.error?.code || (r.status >= 500 ? "upstream_error" : "internal_error"),
        message: body?.error?.message });
    }
    setState({ phase: "done", data: body });
    window.scrollTo({ top: 0 });
  }
  const sample = () => load("/static/sample_briefing.json");
  const run = (t) => {
    const v = (t ?? ticker).trim().toUpperCase();
    if (!v) return;
    setTicker(v);
    history.replaceState(null, "", `?ticker=${encodeURIComponent(v)}`);
    load(`/api/briefing/${encodeURIComponent(v)}`);
  };
  useEffect(() => {
    if (params.get("demo") === "1") sample();
    else if (params.get("ticker")) run(params.get("ticker"));
  }, []);
  const busy = state.phase === "loading";

  return html`<div className="shell">
    <header className="topbar">
      <div className="topbar-in">
        <a className="brand" href="/" aria-label="Advisor Stock Briefing home">
          <span className="mark" aria-hidden="true">AB</span>
          <span><strong>Advisor</strong> Stock Briefing</span>
        </a>
        <form className="search" role="search" onSubmit=${(e) => { e.preventDefault(); run(); }}>
          <label htmlFor="ticker" className="sr">US ticker symbol</label>
          <input id="ticker" value=${ticker} onInput=${(e) => setTicker(e.target.value)} placeholder="Ticker, e.g. AAPL"
            autoComplete="off" autoCapitalize="characters" spellCheck= maxLength= required />
          <button type="submit" className="btn" disabled=${busy}>${busy ? "Generating…" : "Generate briefing"}</button>
          <button type="button" className="btn link" onClick=${sample} disabled=${busy}>Sample</button>
        </form>
      </div>
    </header>
    <main className="container">
      ${state.phase === "idle" && html`<${Welcome} onPick=${run} />`}
      ${busy && html`<${Skeleton} />`}
      ${state.phase === "error" && html`<${ErrorState} code=${state.code} message=${state.message}
        onRetry=${last && state.code !== "invalid_ticker" && state.code !== "unknown_ticker" ? () => load(last) : null} onSample=${sample} />`}
      ${state.phase === "done" && html`<${Briefing} data=${state.data} />`}
    </main>
    <footer className="footer"><div className="container">
      <${Disclaimer} text=${state.data?.disclaimer || DEFAULT_DISCLAIMER} variant="foot" />
      <p>Data: SEC EDGAR, SEC XBRL company facts, Yahoo Finance (may be delayed).</p>
    </div></footer>
  </div>`;
}

createRoot(document.getElementById("root")).render(html`<${App} />`);
