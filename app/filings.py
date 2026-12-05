"""Latest 10-K / 10-Q from EDGAR and extraction of Risk Factors and MD&A."""
from __future__ import annotations

import re
import unicodedata
import warnings

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from . import sec

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

MAX_SECTION_CHARS = 80_000  # keeps LLM prompt bounded; truncation is flagged

_SEP = r"[\s\.,:\-–—\"“”'’()]*"
_MDNA_FALLBACK = (r"management's\s+discussion\s+and\s+analysis\s*$",
                  r"report\s+of\s+independent\s+registered|consolidated\s+statements\s+of\s+income\s*$")
# Per form/section: (start, end) heading patterns tried in order; first span >= MIN_SECTION_CHARS wins.
PATTERNS = {
    "10-K": {
        "risk_factors": [(rf"item{_SEP}1a{_SEP}risk\s+factors",
                          rf"item{_SEP}1b\b|item{_SEP}1c\b|item{_SEP}2{_SEP}properties")],
        "mdna": [(rf"item{_SEP}7{_SEP}management{_SEP}s?\s*discussion",
                  rf"item{_SEP}7a\b|item{_SEP}8{_SEP}financial\s+statements"), _MDNA_FALLBACK],
    },
    "10-Q": {
        "mdna": [(rf"item{_SEP}2{_SEP}management{_SEP}s?\s*discussion",
                  rf"item{_SEP}3{_SEP}quantitative|item{_SEP}4{_SEP}controls"), _MDNA_FALLBACK],
        "risk_factors": [(rf"item{_SEP}1a{_SEP}risk\s+factors",
                          rf"item{_SEP}2{_SEP}unregistered|item{_SEP}[3-6]{_SEP}(defaults|mine|other|exhibits)")],
    },
}
MIN_SECTION_CHARS = 2_000  # shorter spans are usually "refer to Form 10-K" cross-references


def normalize(text: str) -> str:
    """Canonical text form shared by extraction and (later) quote verification."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-")
    lines = (re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln)


_BLOCK_TAGS = ["p", "div", "br", "tr", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6"]


def html_to_text(html: str) -> str:
    """Newlines only after block elements, so styled inline spans (small caps etc.) don't split words."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "ix:header"]):
        tag.decompose()
    for tag in soup.select('[style*="display:none"], [style*="display: none"]'):
        tag.decompose()
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.append("\n")
    for tag in soup.find_all(["td", "th"]):
        tag.append(" ")
    return normalize(soup.get_text(""))


def extract_section(text: str, start_pat: str, end_pat: str) -> str | None:
    """Headings start a line (cross-references sit mid-sentence). For each heading take the span to the
    nearest following end heading, and keep the longest: table-of-contents entries yield tiny spans."""
    starts = [m.start() for m in re.finditer(rf"^(?:{start_pat})", text, re.I | re.M)]
    ends = [m.start() for m in re.finditer(rf"^(?:{end_pat})", text, re.I | re.M)]
    best = ""
    for s in starts:
        e = next((e for e in ends if e > s), len(text))
        if e - s > len(best):
            best = text[s:e]
    return best.strip() or None


def _filing_url(cik: str, accn: str, doc: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/{doc}"


def latest_filings(cik: str) -> list[dict]:
    """Latest 10-K, plus the latest 10-Q if it was filed after that 10-K."""
    recent = sec.get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")["filings"]["recent"]
    rows = [dict(zip(recent, vals)) for vals in zip(*recent.values())]  # newest first
    tenk = next((r for r in rows if r["form"] == "10-K"), None)
    tenq = next((r for r in rows if r["form"] == "10-Q"), None)
    picked = [f for f in (tenk, tenq) if f]
    if tenk and tenq and tenq["filingDate"] < tenk["filingDate"]:
        picked = [tenk]
    return [{
        "form": r["form"],
        "accession": r["accessionNumber"],
        "filing_date": r["filingDate"],
        "period_of_report": r["reportDate"],
        "url": _filing_url(cik, r["accessionNumber"], r["primaryDocument"]),
    } for r in picked]


def load_sections(filing: dict) -> dict:
    text = html_to_text(sec.get_text(filing["url"]))
    out = {}
    for name, candidates in PATTERNS[filing["form"]].items():
        sect = next((x for start, end in candidates
                     if (x := extract_section(text, start, end)) and len(x) >= MIN_SECTION_CHARS), None)
        if sect is None:
            continue
        out[name] = {
            "text": sect[:MAX_SECTION_CHARS],
            "chars": len(sect),
            "truncated": len(sect) > MAX_SECTION_CHARS,
        }
    return out
