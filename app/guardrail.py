"""No-advice guardrail: phrase-level patterns (not bare words) so "Apple sells iPhones" passes."""
from __future__ import annotations

import re

from .schema import Guardrail

_ACT = r"(?:buy|buying|sell|selling|hold|holding|accumulate|accumulating|trim|trimming|add(?:ing)?|short(?:ing)?)"
_PATTERNS = [
    rf"\b(?:should|must|ought to|need to|recommend\w*|advis\w*|suggest\w*|urge\w*)\b[^.]{{0,40}}\b{_ACT}\b",
    r"\b(?:strong|top)\s+(?:buy|sell|hold)\b",
    r"\b(?:is|are|a|as a|rated|rating of|rating is)\s+(?:an?\s+)?(?:strong\s+)?(?:buy|sell)\b",
    r"\b(?:buy|sell|hold)\s+rating\b",
    r"\bprice\s+targets?\b",
    r"\bconsider\s+(?:adding|buying|selling|trimming|reducing|increasing|holding)\b",
    r"\b(?:add|adding|add to|reduce|trim)\b[^.]{0,20}\b(?:your|the)\s+(?:position|holdings?|allocation)\b",
    r"\brat(?:e|ed|ing)\b[^.]{0,40}\b(?:overweight|underweight|outperform|underperform|neutral|buy|sell|hold)\b",
    r"\b(?:good|great|right|best|perfect)\s+time\s+to\s+(?:buy|sell|invest|exit|enter|add|trim)\b",
    rf"\b(?:buy|sell|hold|accumulate|dump)\s+(?:the|this|your)\s+(?:stock|shares|position|dip)\b",
    r"\b(?:undervalued|overvalued)\b",
    r"(?:^|[.!?]\s+)(?:buy|sell|hold|accumulate)(?![-\w])",
    r"\bworth\s+(?:buying|selling|holding)\b",
]
_RE = re.compile("|".join(_PATTERNS), re.I)


def contains_advice(text: str) -> bool:
    return bool(_RE.search(text))


def apply_guardrail(claims: list[dict]) -> tuple[list[dict], Guardrail]:
    kept, notes = [], []
    for c in claims:
        m = _RE.search(c["text"])
        if m:
            notes.append(f"Removed claim containing recommendation language (\"{m.group(0).strip()}\").")
        else:
            kept.append(c)
    return kept, Guardrail(blocked_claims=len(claims) - len(kept), notes=notes)
