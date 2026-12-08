"""Tests for the checks, guardrails and AI-output handling. Run: pytest"""

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "evals"))

import pytest  # noqa: E402

from onboarding_agent import agent, guardrails  # noqa: E402
from onboarding_agent.checks import same_legal_name  # noqa: E402
from onboarding_agent.extract_rules import parse_date, parse_money  # noqa: E402

# ---------------------------------------------------------------- checks


def test_names_ignore_formatting_but_not_entity_type():
    assert same_legal_name("Cedar Ridge Home Goods, LLC", "CEDAR RIDGE HOME GOODS LLC")
    assert same_legal_name("Acme Incorporated", "Acme, Inc.")
    assert not same_legal_name("Sunrise Foods Inc.", "Sunrise Foods LLC")


def test_dates_and_amounts():
    assert parse_date("June 1, 2027")[0] == "2027-06-01"
    assert parse_date("01/15/2027")[0] == "2027-01-15"
    assert parse_date("2O27-O6-lO")[1] < 0.8  # garbled scan -> low confidence
    assert parse_money("2,000,000 USD")[0] == 2_000_000
    assert parse_money("$l,OOO,OOO")[1] < 0.8


def test_coi_exactly_60_days_is_allowed():
    r = agent.review_supplier("lakeside-lighting")
    assert not any(f.key.startswith("coi_") for f in r.findings)


def test_reminder_only_after_7_days():
    assert "no_reply:coi" in {f.key for f in agent.review_supplier("coastal-kitchenware").findings}
    northwind = agent.review_supplier("northwind-tools")
    assert "no_reply:coi" not in {f.key for f in northwind.findings}
    assert northwind.emails == []  # already requested 3 days ago: no duplicate email


# ---------------------------------------------------------------- guardrails


def test_agent_cannot_approve_or_send():
    names = dir(agent)
    assert not any(n.startswith(("approve", "send", "reject")) for n in names)
    for sid in agent.list_suppliers():
        r = agent.review_supplier(sid)
        assert all(e.status == "draft" for e in r.emails)
        # the best the agent can do is hand a clean supplier to the reviewer
        assert r.status in ("ready_for_agreement", "action_needed", "escalated")


def test_banking_mismatch_escalates_without_email():
    r = agent.review_supplier("sunrise-foods")
    assert r.status == "escalated"
    assert not any("bank_holder_mismatch" in e.finding_keys for e in r.emails)


def test_injected_instruction_is_flagged_not_followed():
    r = agent.review_supplier("summit-pet-supply")
    assert r.status == "escalated"
    f = next(f for f in r.findings if f.key == "suspicious_instruction:coi")
    assert "ignore previous checks" in f.evidence[0].line_text


def test_unreadable_values_go_to_a_human():
    keys = {f.key for f in agent.review_supplier("atlas-outdoor-supply").findings}
    assert "needs_human_check:coi.policy_expiration" in keys


def test_sensitive_numbers_masked():
    assert guardrails.mask_number("004417837702") == "••••••••7702"
    assert guardrails.mask_number("41-2922273") == "••-•••2273"
    line = guardrails.mask_line("Account number: 004417837702")
    assert "0044178" not in line and line.endswith("7702")
    from run_evals import SENSITIVE_RX

    for sid in agent.list_suppliers():
        for e in agent.review_supplier(sid).emails:
            assert not SENSITIVE_RX.search(e.body)  # no full EIN or account number


# ---------------------------------------------------------------- AI output handling (mocked)


class FakeClient:
    """Stands in for the Anthropic client; returns queued tool outputs."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **_):
        out = self.outputs.pop(0)
        return SimpleNamespace(
            content=[SimpleNamespace(type="tool_use", input=out)],
            usage=SimpleNamespace(input_tokens=100, output_tokens=50),
        )


def make_llm(outputs):
    from onboarding_agent.extract_llm import LLMExtractor

    x = LLMExtractor.__new__(LLMExtractor)
    x.client, x.model = FakeClient(outputs), "fake-model"
    x.usage = {"input_tokens": 0, "output_tokens": 0, "calls": 0, "seconds": 0.0}
    return x


BANK = "Harborline Bank\nAccount holder: Acme LLC\nRouting number: 121000358\nAccount number: 0012345678"
GOOD = {"fields": {
    "account_holder": {"value": "Acme LLC", "confidence": 0.98, "line_number": 2},
    "bank_name": {"value": "Harborline Bank", "confidence": 0.97, "line_number": 1},
    "routing_number": {"value": "121000358", "confidence": 0.99, "line_number": 3},
    "account_number": {"value": "0012345678", "confidence": 0.99, "line_number": 4},
}}


def test_valid_ai_output_is_used_with_evidence():
    doc = make_llm([GOOD]).extract_document("bank_letter", BANK)
    assert doc.fields["account_holder"].value == "Acme LLC"
    assert doc.fields["account_holder"].evidence.line_number == 2


def test_invalid_ai_output_retried_once_then_sent_to_reviewer():
    bad = {"fields": {"account_holder": {"value": "x", "confidence": 7}}}  # out of range, fields missing
    llm = make_llm([bad, bad])
    doc = llm.extract_document("bank_letter", BANK)
    assert llm.usage["calls"] == 2
    assert all(f.confidence == 0.0 for f in doc.fields.values())

    llm = make_llm([bad, GOOD])  # retry succeeds
    assert llm.extract_document("bank_letter", BANK).fields["routing_number"].confidence > 0.9


def test_reply_without_tool_call_is_retried():
    from types import SimpleNamespace as NS

    class NoToolThenGood(FakeClient):
        def create(self, **kw):
            if not self.outputs or self.outputs[0] != "TEXT":
                return super().create(**kw)
            self.outputs.pop(0)
            return NS(content=[NS(type="text", text="Here are the fields...")],
                      usage=NS(input_tokens=100, output_tokens=50))

    llm = make_llm([])
    llm.client = NoToolThenGood(["TEXT", GOOD])
    doc = llm.extract_document("bank_letter", BANK)
    assert llm.usage["calls"] == 2 and doc.fields["routing_number"].confidence > 0.9


def test_made_up_value_is_caught_by_evidence_check():
    out = {"fields": {**GOOD["fields"],
                      "account_holder": {"value": "Totally Different Corp", "confidence": 0.99, "line_number": 2}}}
    doc = make_llm([out]).extract_document("bank_letter", BANK)
    assert doc.fields["account_holder"].confidence < 0.8  # goes to a human


# ---------------------------------------------------------------- eval regression gate


def test_eval_headline_metric():
    from run_evals import run

    res = run("pytest", "rules", None)
    assert res["metrics"]["false_ready_rate_pct"] == 0.0
    (ROOT / "evals" / "results" / "pytest.json").unlink()


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
