"""The agent loop: extract fields, run checks, draft emails, hand to the reviewer.

The agent prepares the case. It has no way to approve, reject or send.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Optional

from . import config
from .checks import run_all_checks
from .emails import draft_emails
from .extract_rules import extract_document as rules_extract
from .models import Review

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "suppliers"


def ensure_data(data_dir: Path = DATA_DIR) -> None:
    """The dummy data is generated, not committed. Create it on first run."""
    if data_dir == DATA_DIR and not data_dir.exists():
        import runpy

        runpy.run_path(str(ROOT / "scripts" / "generate_data.py"), run_name="__main__")


def list_suppliers(data_dir: Path = DATA_DIR) -> list[str]:
    ensure_data(data_dir)
    return sorted(p.name for p in data_dir.iterdir() if (p / "profile.json").exists())


def load_supplier(supplier_id: str, data_dir: Path = DATA_DIR) -> tuple[dict, dict[str, str]]:
    ensure_data(data_dir)
    folder = data_dir / supplier_id
    profile = json.loads((folder / "profile.json").read_text())
    texts = {doc: (folder / path).read_text() for doc, path in profile["documents"].items()}
    return profile, texts


def make_extractor(mode: str = "auto", model: Optional[str] = None):
    """'rules', 'ai', or 'auto' (AI when an API key is set, otherwise rules)."""
    if mode == "rules" or (mode == "auto" and not os.environ.get("ANTHROPIC_API_KEY")):
        return None
    from .extract_llm import LLMExtractor

    return LLMExtractor(model or config.SMALL_MODEL)


def review_supplier(
    supplier_id: str,
    extractor=None,
    review_date: date = config.REVIEW_DATE,
    data_dir: Path = DATA_DIR,
) -> Review:
    profile, texts = load_supplier(supplier_id, data_dir)

    extract = extractor.extract_document if extractor else rules_extract
    docs = {doc_type: extract(doc_type, text) for doc_type, text in texts.items()}

    findings = run_all_checks(profile, docs, texts, review_date)
    emails = draft_emails(profile, findings)

    if any(f.severity == "high" for f in findings):
        status = "escalated"
    elif findings:  # includes "waiting on a requested document"
        status = "action_needed"
    else:
        status = "ready_for_agreement"

    summaries = {
        "ready_for_agreement": "All checks passed. Ready for the reviewer to approve and move to agreement.",
        "action_needed": f"{len(findings)} finding(s) need the reviewer's decision.",
        "escalated": "High-risk finding. Escalate before anything else.",
    }
    return Review(
        supplier_id=supplier_id,
        legal_name=profile["legal_name"],
        review_date=review_date.isoformat(),
        status=status,
        summary=summaries[status],
        findings=findings,
        emails=emails,
        extracted=docs,
        extractor=extractor.model if extractor else "rules",
        usage=dict(extractor.usage) if extractor else {},
    )
