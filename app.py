"""Reviewer web page for the supplier onboarding agent (demo).

  streamlit run app.py

The reviewer makes every decision here. Approving an email only marks it
approved: this demo never sends anything.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from onboarding_agent import config  # noqa: E402
from onboarding_agent.agent import list_suppliers, load_supplier, make_extractor, review_supplier  # noqa: E402
from onboarding_agent.guardrails import mask_line  # noqa: E402

st.set_page_config(page_title="Supplier onboarding review", layout="wide")

STATUS = {
    "ready_for_agreement": ("Ready for agreement", "green"),
    "action_needed": ("Action needed", "orange"),
    "escalated": ("Escalated", "red"),
}
SEVERITY = {"high": "🔴 High risk", "action": "🟠 Needs decision", "info": "⚪ Info"}
RESPONSE = {
    "draft_email": "Agent drafted an email",
    "escalate": "Agent escalated (no email)",
    "human_check": "Agent did not guess: human check",
    "none": "No action yet",
}


@st.cache_data(show_spinner=False)
def run_review(supplier_id: str, mode: str):
    return review_supplier(supplier_id, make_extractor(mode)).model_dump()


# ---------------------------------------------------------------- sidebar
st.sidebar.title("Northpoint Retail")
st.sidebar.caption("Supplier onboarding review · fictional demo data")
has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
mode = st.sidebar.radio(
    "Extraction",
    ["rules", "ai"] if has_key else ["rules"],
    format_func=lambda m: "Rules (free)" if m == "rules" else f"AI ({config.SMALL_MODEL})",
    help=None if has_key else "Set ANTHROPIC_API_KEY to enable AI extraction.",
)
reviews = {sid: run_review(sid, mode) for sid in list_suppliers()}
PRIORITY = {"escalated": 0, "action_needed": 1, "ready_for_agreement": 2}
ids = sorted(reviews, key=lambda s: (PRIORITY[reviews[s]["status"]], s))  # riskiest first
choice = st.sidebar.radio(
    "Supplier queue",
    ids,
    format_func=lambda s: f"{'🟢' if reviews[s]['status'] == 'ready_for_agreement' else '🔴' if reviews[s]['status'] == 'escalated' else '🟠'}  {reviews[s]['legal_name']}",
)
st.sidebar.caption(f"Review date: {config.REVIEW_DATE}")

if "decisions" not in st.session_state:
    st.session_state.decisions = {}

tab_review, tab_docs, tab_evals = st.tabs(["Review", "Documents", "Eval results"])

# ---------------------------------------------------------------- review
with tab_review:
    r = reviews[choice]
    label, color = STATUS[r["status"]]
    st.header(r["legal_name"])
    st.markdown(f"**Status:** :{color}[{label}] · {r['summary']} · extractor: `{r['extractor']}`")
    st.info("The agent prepares the case. You make every decision, and nothing is sent from this demo.")

    if not r["findings"]:
        st.success("All checks passed: required documents present, insurance valid, names and numbers consistent.")
        if st.button("Approve and move to agreement", key=f"approve-{choice}"):
            st.session_state.decisions[choice] = "approved for agreement"
        if st.session_state.decisions.get(choice):
            st.write(f"Decision recorded: **{st.session_state.decisions[choice]}**")

    for i, f in enumerate(r["findings"]):
        with st.container(border=True):
            st.markdown(f"**{f['title']}**  \n{SEVERITY[f['severity']]} · {RESPONSE[f['response']]}")
            st.write(f["detail"])
            for e in f["evidence"]:
                st.caption(f"Source: {config.DOCUMENT_LABELS[e['document']]}, line {e['line_number']}")
                st.code(mask_line(e["line_text"]), language=None)
            st.markdown(f"*You decide:* {f['reviewer_decides']}")

    if r["emails"]:
        st.subheader("Draft emails")
    for j, e in enumerate(r["emails"]):
        key = f"{choice}-email-{j}"
        with st.container(border=True):
            st.markdown(f"**To:** {e['to']}  \n**Subject:** {e['subject']}")
            st.text_area("Body (edit before approving)", e["body"], height=260, key=f"body-{key}")
            c1, c2, _ = st.columns([1, 1, 4])
            if c1.button("Approve draft", key=f"ok-{key}"):
                st.session_state.decisions[key] = "approved (demo: not sent)"
            if c2.button("Discard", key=f"no-{key}"):
                st.session_state.decisions[key] = "discarded"
            if key in st.session_state.decisions:
                st.write(f"Decision recorded: **{st.session_state.decisions[key]}**")

# ---------------------------------------------------------------- documents
with tab_docs:
    _, texts = load_supplier(choice)
    cited = {(e["document"], e["line_number"]) for f in reviews[choice]["findings"] for e in f["evidence"]}
    st.caption("Tax IDs and account numbers are masked. Lines marked ◀ are cited by a finding.")
    for doc, text in texts.items():
        st.markdown(f"**{config.DOCUMENT_LABELS[doc]}**")
        numbered = "\n".join(
            f"{n:>2}  {mask_line(line)}{'   ◀' if (doc, n) in cited else ''}"
            for n, line in enumerate(text.splitlines(), 1)
        )
        st.code(numbered, language=None)
    missing = [d for d in config.REQUIRED_DOCUMENTS if d not in texts]
    for d in missing:
        st.warning(f"Not uploaded: {config.DOCUMENT_LABELS[d]}")

# ---------------------------------------------------------------- evals
with tab_evals:
    st.subheader("How the agent improved")
    st.caption("16 fictional suppliers scored against a hand-written answer key. See evals/CHANGELOG.md.")
    rows = []
    hist = ROOT / "evals" / "results" / "history.json"
    for h in json.loads(hist.read_text()) if hist.exists() else []:
        m = h["metrics"]
        rows.append({
            "Version": h["version"],
            "Change": h["change"],
            "False-ready %": m["false_ready_rate_pct"],
            "Problems caught %": m["recall_pct"],
            "Flag precision %": m["precision_pct"],
            "Extraction %": m["extraction_accuracy_pct"],
            "Email quality %": m["email_quality_pct"],
        })
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
    st.markdown(
        "**Headline metric: false-ready rate.** A bad supplier marked ready costs far more than "
        "one extra email, so this number has to stay at 0%."
    )
    st.caption("These rules were tuned on the same 16 suppliers, so 100% shows the fixes worked, "
               "not that new documents will score 100%.")
