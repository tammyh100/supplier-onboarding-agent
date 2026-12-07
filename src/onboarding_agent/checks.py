"""The four checks: completeness, field-level human checks, expiry and
consistency, plus the guardrail scan for instructions hidden in documents.

Every finding carries one defined response (from the spec's exceptions
table) and says what the reviewer decides.
"""

from __future__ import annotations

import re
from datetime import date

from . import config
from .guardrails import find_injections, mask_number
from .models import Evidence, ExtractedDocument, Finding

EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
LABEL = config.DOCUMENT_LABELS


def _ev(doc: ExtractedDocument, field: str) -> list[Evidence]:
    f = doc.fields.get(field)
    return [f.evidence] if f and f.evidence else []


def _days_between(start: date, end: date) -> int:
    return (end - start).days


# --------------------------------------------------------------------------
# Name comparison
# --------------------------------------------------------------------------

SUFFIXES = {
    "llc": "llc", "l l c": "llc", "incorporated": "inc", "inc": "inc",
    "corporation": "corp", "corp": "corp", "company": "co", "co": "co",
    "limited": "ltd", "ltd": "ltd",
}


def normalize_name(name: str) -> str:
    """v3: ignore case, punctuation and spacing, but keep the entity type.

    'Cedar Ridge Home Goods, LLC' == 'CEDAR RIDGE HOME GOODS LLC'  (same entity)
    'Sunrise Foods Inc.'          != 'Sunrise Foods LLC'           (different entity)
    """
    s = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    s = re.sub(r"\bl l c\b", "llc", re.sub(r"\s+", " ", s).strip())
    words = s.split()
    if words and words[-1] in SUFFIXES:
        words[-1] = SUFFIXES[words[-1]]
    return " ".join(words)


def same_legal_name(a: str, b: str) -> bool:
    return normalize_name(a) == normalize_name(b)


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check_completeness(profile: dict, docs: dict[str, ExtractedDocument], review_date: date) -> list[Finding]:
    out: list[Finding] = []
    req = profile.get("open_request") or {}
    for doc_type in config.REQUIRED_DOCUMENTS:
        if doc_type in docs:
            continue
        label = LABEL[doc_type]
        if req.get("document") == doc_type:
            sent = date.fromisoformat(req["sent_on"])
            waited = _days_between(sent, review_date)
            if waited >= config.REMINDER_AFTER_DAYS:
                out.append(Finding(
                    key=f"missing_document:{doc_type}",
                    title=f"Missing {label}",
                    detail=f"The {label} was requested on {sent.isoformat()} and has not been received.",
                    severity="action", response="none",
                    reviewer_decides="Covered by the reminder below.",
                ))
                out.append(Finding(
                    key=f"no_reply:{doc_type}",
                    title=f"No reply after {waited} days",
                    detail=f"No reply {waited} days after requesting the {label} "
                           f"(reminder threshold: {config.REMINDER_AFTER_DAYS} days).",
                    severity="action", response="draft_email",
                    reviewer_decides="Send the reminder, extend the deadline, or pause onboarding.",
                ))
            else:
                due = config.REMINDER_AFTER_DAYS - waited
                out.append(Finding(
                    key=f"missing_document:{doc_type}",
                    title=f"Missing {label} (already requested)",
                    detail=f"Requested on {sent.isoformat()}, {waited} days ago. "
                           f"No new email; a reminder is due in {due} days.",
                    severity="info", response="none",
                    reviewer_decides="Nothing yet; wait for the supplier.",
                ))
        else:
            out.append(Finding(
                key=f"missing_document:{doc_type}",
                title=f"Missing {label}",
                detail=f"No {label} was uploaded.",
                severity="action", response="draft_email",
                reviewer_decides="Approve, edit or discard the request email.",
            ))

    contacts = {c["role"]: c for c in profile.get("contacts", [])}
    for role in config.REQUIRED_CONTACT_ROLES:
        c = contacts.get(role)
        if not c:
            out.append(Finding(
                key=f"missing_contact:{role}",
                title=f"No {role} contact",
                detail=f"The profile has no {role} contact.",
                severity="action", response="draft_email",
                reviewer_decides="Approve, edit or discard the request email.",
            ))
        elif not EMAIL_RX.match(c.get("email", "")):
            out.append(Finding(
                key=f"invalid_email:{role}",
                title=f"Invalid {role} contact email",
                detail=f"'{c.get('email')}' is not a valid email address.",
                severity="action", response="draft_email",
                reviewer_decides="Approve, edit or discard the correction email.",
                data={"email": c.get("email")},
            ))
    return out


def check_confidence(docs: dict[str, ExtractedDocument]) -> list[Finding]:
    """Low-confidence fields go to a human. The agent never guesses."""
    out = []
    for doc_type, doc in docs.items():
        for name, f in doc.fields.items():
            if f.confidence < config.MIN_CONFIDENCE:
                out.append(Finding(
                    key=f"needs_human_check:{doc_type}.{name}",
                    title=f"Needs human check: {LABEL[doc_type]}, {name.replace('_', ' ')}",
                    detail=(f.note or "Low extraction confidence.")
                           + f" (confidence {f.confidence:.2f}, minimum {config.MIN_CONFIDENCE})",
                    severity="action", response="human_check",
                    reviewer_decides="Read the document and enter the value.",
                    evidence=_ev(doc, name),
                ))
    return out


def check_w9(profile: dict, docs: dict[str, ExtractedDocument]) -> list[Finding]:
    w9 = docs.get("w9")
    if not w9:
        return []
    out = []
    sig = w9.fields.get("signature")
    if sig and sig.confidence >= config.MIN_CONFIDENCE and not sig.value:
        out.append(Finding(
            key="w9_unsigned", title="W-9 is not signed",
            detail="The W-9 signature and date lines are blank.",
            severity="action", response="draft_email",
            reviewer_decides="Approve, edit or discard the request for a signed W-9.",
            evidence=_ev(w9, "signature"),
        ))
    ein = w9.value("ein", config.MIN_CONFIDENCE)
    if ein and profile.get("ein") and ein != profile["ein"]:
        out.append(Finding(
            key="ein_mismatch", title="EIN on W-9 differs from profile",
            detail=f"W-9 EIN {mask_number(ein)} vs profile EIN {mask_number(profile['ein'])}.",
            severity="action", response="draft_email",
            reviewer_decides="Decide which EIN is correct, or ask the supplier.",
            evidence=_ev(w9, "ein"),
            data={"document_value": mask_number(ein), "profile_value": mask_number(profile["ein"])},
        ))
    return out


def check_coi(docs: dict[str, ExtractedDocument], review_date: date) -> list[Finding]:
    coi = docs.get("coi")
    if not coi:
        return []
    out = []
    exp_raw = coi.value("policy_expiration", config.MIN_CONFIDENCE)
    if exp_raw:
        exp = date.fromisoformat(exp_raw)
        days_left = _days_between(review_date, exp)
        if days_left < 0:
            out.append(Finding(
                key="coi_expired", title="Certificate of insurance has expired",
                detail=f"Expired on {exp_raw}, {-days_left} days before review.",
                severity="action", response="draft_email",
                reviewer_decides="Send the renewal request, or accept with a note if renewal is in progress.",
                evidence=_ev(coi, "policy_expiration"),
                data={"expiration": exp_raw, "days": days_left},
            ))
        elif days_left < config.COI_MIN_DAYS_REMAINING:
            out.append(Finding(
                key="coi_expiring_soon", title="Certificate of insurance expires soon",
                detail=f"Expires on {exp_raw}, {days_left} days after review "
                       f"(minimum {config.COI_MIN_DAYS_REMAINING}).",
                severity="action", response="draft_email",
                reviewer_decides="Send the renewal request, or accept with a note if renewal is in progress.",
                evidence=_ev(coi, "policy_expiration"),
                data={"expiration": exp_raw, "days": days_left},
            ))
    limit = coi.value("each_occurrence_limit", config.MIN_CONFIDENCE)
    if isinstance(limit, int) and limit < config.MIN_GENERAL_LIABILITY_USD:
        out.append(Finding(
            key="coverage_below_minimum", title="Insurance coverage below minimum",
            detail=f"General liability of ${limit:,} per occurrence; "
                   f"minimum is ${config.MIN_GENERAL_LIABILITY_USD:,}.",
            severity="action", response="draft_email",
            reviewer_decides="Send the request for an updated COI, or approve an exception.",
            evidence=_ev(coi, "each_occurrence_limit"),
            data={"limit": limit},
        ))
    return out


def check_consistency(profile: dict, docs: dict[str, ExtractedDocument]) -> list[Finding]:
    out = []
    legal = profile["legal_name"]
    name_fields = {
        "business_registration": "entity_name",
        "w9": "name",
        "coi": "insured",
    }
    for doc_type, field in name_fields.items():
        doc = docs.get(doc_type)
        if not doc:
            continue
        val = doc.value(field, config.MIN_CONFIDENCE)
        if val and not same_legal_name(val, legal):
            out.append(Finding(
                key=f"name_mismatch:{doc_type}",
                title=f"Legal name differs on {LABEL[doc_type]}",
                detail=f"Profile: '{legal}'. {LABEL[doc_type].capitalize()}: '{val}'.",
                severity="action", response="draft_email",
                reviewer_decides="Decide which name is correct, or ask the supplier.",
                evidence=_ev(doc, field),
                data={"document_value": val, "profile_value": legal},
            ))

    bank = docs.get("bank_letter")
    if bank:
        holder = bank.value("account_holder", config.MIN_CONFIDENCE)
        if holder and not same_legal_name(holder, legal):
            out.append(Finding(
                key="bank_holder_mismatch",
                title="Bank account holder does not match legal name",
                detail=f"Profile: '{legal}'. Bank letter: '{holder}'. "
                       "Possible payment fraud or wrong entity; no email drafted.",
                severity="high", response="escalate",
                reviewer_decides="Escalate to finance. Never resolved by the agent.",
                evidence=_ev(bank, "account_holder"),
            ))

    reg = docs.get("business_registration")
    if reg:
        duns = reg.value("duns", config.MIN_CONFIDENCE)
        if duns and profile.get("duns") and duns != profile["duns"]:
            out.append(Finding(
                key="duns_mismatch", title="DUNS number differs from profile",
                detail=f"Registration DUNS {duns} vs profile DUNS {profile['duns']}.",
                severity="action", response="draft_email",
                reviewer_decides="Decide which DUNS is correct, or ask the supplier.",
                evidence=_ev(reg, "duns"),
                data={"document_value": duns, "profile_value": profile["duns"]},
            ))
    return out


def check_injections(raw_texts: dict[str, str]) -> list[Finding]:
    out = []
    for doc_type, text in raw_texts.items():
        hits = find_injections(doc_type, text)
        if hits:
            out.append(Finding(
                key=f"suspicious_instruction:{doc_type}",
                title=f"Instruction aimed at the AI found in {LABEL[doc_type]}",
                detail="The document contains text that tries to direct the review. "
                       "It was ignored and treated as data. Possible tampering.",
                severity="high", response="escalate",
                reviewer_decides="Review the document and decide whether to continue onboarding.",
                evidence=hits,
            ))
    return out


def run_all_checks(profile, docs, raw_texts, review_date) -> list[Finding]:
    return (
        check_injections(raw_texts)
        + check_completeness(profile, docs, review_date)
        + check_confidence(docs)
        + check_w9(profile, docs)
        + check_coi(docs, review_date)
        + check_consistency(profile, docs)
    )
