"""Model comparison: run the same evals with a small and a large model.

Needs ANTHROPIC_API_KEY. For the cost column, first fill in
MODEL_PRICES_PER_MTOK in src/onboarding_agent/config.py from Anthropic's
current pricing page.

  python scripts/compare_models.py
  python scripts/compare_models.py --models claude-haiku-5-5 claude-sonnet-5-5

Writes evals/results/model_comparison.md with one row per model, plus the
free rules extractor as a baseline.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "evals"))

from onboarding_agent import config  # noqa: E402
from run_evals import report, run  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--models", nargs="+", default=[config.SMALL_MODEL, config.LARGE_MODEL])
    args = p.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY to run the model comparison.")

    runs = [run("compare-rules", "rules", None)]
    for model in args.models:
        runs.append(run(f"compare-{model}", "ai", model))
    for r in runs:
        report(r)

    lines = [
        "# Model comparison (extraction step)",
        "",
        f"{runs[0]['suppliers']} suppliers, same answer key, review date {config.REVIEW_DATE}.",
        "",
        "| Extractor | False-ready | Problems caught | Flag precision | Extraction | Cost per supplier | Time per supplier |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in runs:
        m = r["metrics"]
        if r["extractor"] == "rules":
            cost = "free"
        elif r["cost_per_supplier_usd"] is not None:
            cost = f"${r['cost_per_supplier_usd']:.4f}"
        else:
            cost = "set prices in config"
        lines.append(
            f"| {r['extractor']} | {m['false_ready_rate_pct']}% | {m['recall_pct']}% | {m['precision_pct']}% "
            f"| {m['extraction_accuracy_pct']}% | {cost} | {r['seconds_per_supplier']}s |"
        )
    out = ROOT / "evals" / "results" / "model_comparison.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"\nWrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
