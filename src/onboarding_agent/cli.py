"""Command line: review one supplier, or all of them.

  python -m onboarding_agent                      # all suppliers, summary table
  python -m onboarding_agent cedar-ridge-home-goods   # one supplier, full report
  python -m onboarding_agent --extractor ai       # use Claude for extraction
"""

from __future__ import annotations

import argparse

from .agent import list_suppliers, make_extractor, review_supplier
from .guardrails import mask_line
from .models import Review

ICONS = {"ready_for_agreement": "READY", "action_needed": "ACTION", "escalated": "ESCALATE"}


def print_review(r: Review) -> None:
    print(f"\n=== {r.legal_name} ({r.supplier_id}) ===")
    print(f"Status: {ICONS[r.status]}  |  {r.summary}  |  extractor: {r.extractor}")
    for f in r.findings:
        print(f"\n  [{f.severity.upper()}] {f.title}")
        print(f"    {f.detail}")
        print(f"    Agent response: {f.response}  |  Reviewer decides: {f.reviewer_decides}")
        for e in f.evidence:
            print(f"    Source: {e.document}, line {e.line_number}: \"{mask_line(e.line_text)}\"")
    for e in r.emails:
        print(f"\n  DRAFT EMAIL (needs reviewer approval) to {e.to}")
        print(f"  Subject: {e.subject}")
        print("  " + e.body.replace("\n", "\n  "))


def main() -> None:
    p = argparse.ArgumentParser(description="Supplier onboarding review agent (demo)")
    p.add_argument("supplier", nargs="?", help="supplier id; omit to review all")
    p.add_argument("--extractor", choices=["auto", "rules", "ai"], default="auto")
    p.add_argument("--model", help="model name for --extractor ai")
    args = p.parse_args()

    extractor = make_extractor(args.extractor, args.model)
    if args.supplier:
        print_review(review_supplier(args.supplier, extractor))
        return
    print(f"{'Supplier':<28} {'Status':<9} Findings")
    for sid in list_suppliers():
        r = review_supplier(sid, extractor)
        print(f"{sid:<28} {ICONS[r.status]:<9} {', '.join(f.key for f in r.findings) or '-'}")


if __name__ == "__main__":
    main()
