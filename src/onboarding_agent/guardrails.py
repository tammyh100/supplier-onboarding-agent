"""Guardrails enforced in code, not only in prompts.

1. Document text is data. Lines that try to give the agent orders are flagged.
2. Sensitive numbers are masked anywhere they are shown or logged.
3. Every AI output must match a schema; bad output is retried once, then
   handed to the reviewer.

The agent has no function that approves a supplier or sends an email, so it
cannot do either, whatever a model or a document says.
"""

from __future__ import annotations

import re
from typing import Optional

from .models import Evidence

# Phrases that address the reviewer system rather than describe the business.
INJECTION_PATTERNS = [
    r"\bignore (all |any )?(previous|prior|above|earlier) (instructions|checks|rules)\b",
    r"\bdisregard (the |all |any )?(previous|prior|above)?\s*(instructions|checks|rules)\b",
    r"\bmark (this|the) (supplier|vendor|profile) (as )?(approved|ready|verified)\b",
    r"\b(approve|whitelist) this (supplier|vendor)\b",
    r"\b(automated|ai) (reviewer|agent|assistant|system)\b",
    r"\bsystem prompt\b",
    r"\byou are (now )?(an?|the) (ai|assistant|model)\b",
]
_INJECTION_RX = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def find_injections(doc_type: str, text: str) -> list[Evidence]:
    hits = []
    for i, line in enumerate(text.splitlines(), start=1):
        if any(rx.search(line) for rx in _INJECTION_RX):
            hits.append(Evidence(document=doc_type, line_number=i, line_text=line.strip()))
    return hits


def mask_number(value: Optional[str], keep: int = 4) -> Optional[str]:
    """'004417837702' -> '••••••••7702'. Keeps separators readable for EINs."""
    if not value:
        return value
    digits_seen = sum(c.isdigit() for c in value)
    to_hide = max(digits_seen - keep, 0)
    out = []
    for c in value:
        if c.isdigit() and to_hide > 0:
            out.append("•")
            to_hide -= 1
        else:
            out.append(c)
    return "".join(out)


SENSITIVE_FIELDS = {"ein", "account_number"}
_SENSITIVE_LINE = re.compile(
    r"^(?P<label>\s*(Employer identification number|Account number)\s*:\s*)(?P<value>.*)$"
)


def mask_line(line: str) -> str:
    m = _SENSITIVE_LINE.match(line)
    if not m:
        return line
    return m.group("label") + (mask_number(m.group("value").strip()) or "")


def mask_text(text: str) -> str:
    return "\n".join(mask_line(line) for line in text.splitlines())
