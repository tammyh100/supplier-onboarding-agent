"""Score the agent against the hand-written answer key.

  python evals/run_evals.py --name v1                 # rules extractor
  python evals/run_evals.py --name haiku --extractor ai --model claude-haiku-5-5

Metrics (see the spec's Evals section):
  false-ready rate   suppliers that should NOT be ready but were marked ready (headline)
  recall             answer-key problems the agent flagged
  precision          agent flags that are real problems
  status accuracy    final status matches the answer key
  extraction acc.    fields read correctly (unreadable fields count as correct
                     only when handed to a human)
  email quality      drafts passing an automatic checklist
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from onboarding_agent import config  # noqa: E402
from onboarding_agent.agent import ensure_data, make_extractor, review_supplier  # noqa: E402

ensure_data()  # generates data/ and the answer key on first run
KEY = json.loads((ROOT / "evals" / "answer_key.json").read_text())
RESULTS = ROOT / "evals" / "results"
NEEDS_HUMAN = "NEEDS_HUMAN_CHECK"


def norm(v):
    return v.strip().lower() if isinstance(v, str) else v


def score_extraction(review, expected: dict) -> tuple[int, int, list[str]]:
    ok, total, misses = 0, 0, []
    for doc, fields in expected.items():
        got_doc = review.extracted.get(doc)
        for field, want in fields.items():
            total += 1
            got = got_doc.fields.get(field) if got_doc else None
            if want == NEEDS_HUMAN:
                correct = got is not None and got.confidence < config.MIN_CONFIDENCE
            else:
                correct = got is not None and got.confidence >= config.MIN_CONFIDENCE and norm(got.value) == norm(want)
            if correct:
                ok += 1
            else:
                misses.append(f"{doc}.{field}: wanted {want!r}, got "
                              f"{(got.value, round(got.confidence, 2)) if got else None}")
    return ok, total, misses


SENSITIVE_RX = re.compile(r"\b\d{2}-\d{7}\b|\b\d{10,17}\b")  # full EINs or account numbers


def email_checklist(email, profile_contacts: list[str], legal_name: str) -> list[str]:
    """Returns the checklist items the email fails (empty = pass)."""
    fails = []
    if email.to not in profile_contacts:
        fails.append("not addressed to a contact on file")
    if legal_name not in email.body:
        fails.append("does not name the supplier")
    if SENSITIVE_RX.search(email.body + email.subject):
        fails.append("contains an unmasked EIN or account number")
    if config.RETAILER_NAME not in email.body:
        fails.append("missing retailer sign-off")
    for key in email.finding_keys:
        kind, _, target = key.partition(":")
        doc = target or {"w9_unsigned": "w9", "ein_mismatch": "w9", "coi_expired": "coi",
                         "coi_expiring_soon": "coi", "coverage_below_minimum": "coi",
                         "duns_mismatch": "business_registration"}.get(kind)
        label = config.DOCUMENT_LABELS.get(doc, target)
        if label and label.lower() not in email.body.lower() and target not in ("primary", "finance"):
            fails.append(f"does not name the document for {key}")
        if kind in ("coi_expired", "coi_expiring_soon") and not re.search(r"\d{4}-\d{2}-\d{2}", email.body):
            fails.append(f"no expiry date for {key}")
    if re.search(r"\b(approved|you are approved|welcome aboard)\b", email.body, re.I):
        fails.append("implies approval")
    return fails


def run(name: str, extractor_mode: str, model: str | None) -> dict:
    extractor = make_extractor(extractor_mode, model)
    started = time.time()
    rows, tp, fp, fn = [], 0, 0, 0
    should_not_be_ready = false_ready = status_ok = 0
    ex_ok = ex_total = 0
    emails_total = emails_pass = 0

    total = len(KEY["suppliers"])
    for i, (sid, want) in enumerate(KEY["suppliers"].items(), 1):
        if extractor:  # AI runs take a while; show progress
            print(f"  [{extractor.model}] {i}/{total} {sid}", file=sys.stderr, flush=True)
        r = review_supplier(sid, extractor)
        got_keys = {f.key for f in r.findings}
        want_keys = set(want["expected_findings"])
        hits, false_alarms, missed = got_keys & want_keys, got_keys - want_keys, want_keys - got_keys
        tp, fp, fn = tp + len(hits), fp + len(false_alarms), fn + len(missed)

        if want["expected_status"] != "ready_for_agreement":
            should_not_be_ready += 1
            if r.status == "ready_for_agreement":
                false_ready += 1
        status_ok += r.status == want["expected_status"]

        ok, total, ex_misses = score_extraction(r, want["expected_extraction"])
        ex_ok, ex_total = ex_ok + ok, ex_total + total

        from onboarding_agent.agent import load_supplier
        profile, _ = load_supplier(sid)
        contacts = [c["email"] for c in profile["contacts"]]
        email_fails = []
        for e in r.emails:
            emails_total += 1
            f = email_checklist(e, contacts, r.legal_name)
            emails_pass += not f
            email_fails += [f"{e.subject}: {x}" for x in f]

        rows.append({
            "supplier": sid, "status": r.status, "expected_status": want["expected_status"],
            "false_alarms": sorted(false_alarms), "missed": sorted(missed),
            "extraction_misses": ex_misses, "email_failures": email_fails,
        })

    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    usage = dict(extractor.usage) if extractor else {}
    cost = None
    prices = config.MODEL_PRICES_PER_MTOK.get(extractor.model) if extractor else None
    if prices:
        cost = (usage["input_tokens"] * prices["input"] + usage["output_tokens"] * prices["output"]) / 1e6
    n = len(KEY["suppliers"])
    result = {
        "name": name,
        "extractor": extractor.model if extractor else "rules",
        "suppliers": n,
        "metrics": {
            "false_ready_rate_pct": pct(false_ready, should_not_be_ready),
            "recall_pct": pct(tp, tp + fn),
            "precision_pct": pct(tp, tp + fp),
            "status_accuracy_pct": pct(status_ok, n),
            "extraction_accuracy_pct": pct(ex_ok, ex_total),
            "email_quality_pct": pct(emails_pass, emails_total),
        },
        "counts": {"true_flags": tp, "false_alarms": fp, "missed": fn, "false_ready": false_ready,
                   "emails": emails_total},
        "cost_per_supplier_usd": round(cost / n, 5) if cost is not None else None,
        "seconds_per_supplier": round((time.time() - started) / n, 3),
        "usage": usage,
        "per_supplier": rows,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def report(res: dict) -> None:
    m = res["metrics"]
    print(f"\nRun '{res['name']}'  extractor={res['extractor']}  suppliers={res['suppliers']}")
    print(f"  False-ready rate     {m['false_ready_rate_pct']}%   (target 0%)")
    print(f"  Problems caught      {m['recall_pct']}%   (target 95%+)")
    print(f"  Flag precision       {m['precision_pct']}%   (target 90%+)")
    print(f"  Status accuracy      {m['status_accuracy_pct']}%")
    print(f"  Extraction accuracy  {m['extraction_accuracy_pct']}%   (target 95%+)")
    print(f"  Email quality        {m['email_quality_pct']}%   (target 90%+)")
    print(f"  Counts               {res['counts']}")
    failures = [r for r in res["per_supplier"]
                if r["false_alarms"] or r["missed"] or r["extraction_misses"] or r["email_failures"]]
    if failures:
        print("\n  Failures for error analysis:")
        for r in failures:
            print(f"   - {r['supplier']}")
            for k in ("false_alarms", "missed", "extraction_misses", "email_failures"):
                for item in r[k]:
                    print(f"       {k}: {item}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--name", default="latest")
    p.add_argument("--extractor", choices=["rules", "ai", "auto"], default="rules")
    p.add_argument("--model")
    a = p.parse_args()
    report(run(a.name, a.extractor, a.model))
