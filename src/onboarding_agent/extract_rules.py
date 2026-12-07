"""Rule-based extraction: free, no API key, works on the demo's documents.

Each field is found by its label. Every value carries the line it came from
and a confidence score. Values that don't parse cleanly get low confidence,
so they go to a human instead of being guessed.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Callable, Optional

from .models import Evidence, ExtractedDocument, ExtractedField

Parsed = tuple[object, float, Optional[str]]  # value, confidence, note


def parse_text(raw: str) -> Parsed:
    raw = raw.strip()
    return (raw or None), 1.0, (None if raw else "blank on the document")


DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"]  # v2: US and long forms


def parse_date(raw: str) -> Parsed:
    raw = raw.strip()
    if not raw:
        return None, 1.0, "blank on the document"
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat(), 0.95, None
        except ValueError:
            continue
    return None, 0.3, f"could not read date '{raw}'"


def parse_money(raw: str) -> Parsed:
    raw = raw.strip()
    m = re.fullmatch(r"\$?\s*([\d,]+)(?:\s*USD)?", raw)
    if not m:
        return None, 0.3, f"could not read amount '{raw}'"
    return int(m.group(1).replace(",", "")), 0.95, None


def pattern(regex: str, label: str) -> Callable[[str], Parsed]:
    def parse(raw: str) -> Parsed:
        raw = raw.strip()
        if not raw:
            return None, 1.0, "blank on the document"
        if re.fullmatch(regex, raw):
            return raw, 0.95, None
        return raw, 0.5, f"{label} '{raw}' is not in the expected format"

    return parse


# document -> field -> (label regex, parser)
FIELD_SPECS: dict[str, dict[str, tuple[str, Callable[[str], Parsed]]]] = {
    "business_registration": {
        "entity_name": (r"Entity name", parse_text),
        "duns": (r"D-U-N-S Number", pattern(r"\d{9}", "DUNS")),
    },
    "w9": {
        "name": (r"1 Name \(as shown on your income tax return\)", parse_text),
        "ein": (r"Employer identification number", pattern(r"\d{2}-\d{7}", "EIN")),
        "signature": (r"Signature of U\.S\. person", parse_text),
        "signed_date": (r"Date", parse_date),
    },
    "coi": {
        "insured": (r"Insured", parse_text),
        "insurer": (r"Insurer", parse_text),
        "policy_number": (r"Policy number", parse_text),
        "each_occurrence_limit": (r"Each occurrence limit", parse_money),
        "policy_expiration": (r"Policy expiration", parse_date),
    },
    "bank_letter": {
        "account_holder": (r"Account holder", parse_text),
        "bank_name": (None, parse_text),  # first line of the letter
        "routing_number": (r"Routing number", pattern(r"\d{9}", "routing number")),
        "account_number": (r"Account number", pattern(r"\d{6,17}", "account number")),
    },
}


def extract_document(doc_type: str, text: str) -> ExtractedDocument:
    lines = text.splitlines()
    fields: dict[str, ExtractedField] = {}
    for field, (label, parser) in FIELD_SPECS[doc_type].items():
        found = None
        if label is None:
            for i, line in enumerate(lines, start=1):
                if line.strip():
                    found = (i, line, line)
                    break
        else:
            rx = re.compile(rf"^\s*{label}\s*:\s*(.*)$")
            for i, line in enumerate(lines, start=1):
                m = rx.match(line)
                if m:
                    found = (i, line, m.group(1))
                    break
        if found is None:
            fields[field] = ExtractedField(
                name=field, value=None, confidence=0.0, note="label not found on the document"
            )
            continue
        line_no, line, raw = found
        value, conf, note = parser(raw)
        fields[field] = ExtractedField(
            name=field,
            value=value,
            confidence=conf,
            note=note,
            evidence=Evidence(document=doc_type, line_number=line_no, line_text=line.strip()),
        )
    return ExtractedDocument(document=doc_type, fields=fields, extractor="rules")
