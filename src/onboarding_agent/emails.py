"""Draft follow-up emails. Drafts only: nothing here can send email.

Design choice: one consolidated request per supplier instead of one email per
problem, so the supplier gets a single clear list. Reminders are separate.
Sensitive numbers only ever appear masked.
"""

from __future__ import annotations

from . import config
from .models import DraftEmail, Finding

LABEL = config.DOCUMENT_LABELS


def _request_line(f: Finding) -> str:
    """v4: always use the document's full name, as the supplier sees it in the portal,
    and build each line from structured values instead of reworded detail text."""
    kind, _, target = f.key.partition(":")
    d = f.data
    coi, w9 = LABEL["coi"], LABEL["w9"]
    if kind == "missing_document":
        return f"Please upload your {LABEL[target]}."
    if kind == "missing_contact":
        return f"Please add a {target} contact (name and email) to your supplier profile."
    if kind == "invalid_email":
        return (f"The {target} contact email in your supplier profile ({d.get('email')}) is not a valid "
                "address. Please correct it.")
    if kind == "w9_unsigned":
        return f"Your {w9} is not signed. Please upload a signed and dated {w9}."
    if kind == "ein_mismatch":
        return (f"The EIN on your {w9} (ending {d['document_value'][-4:]}) does not match the EIN in your "
                f"profile (ending {d['profile_value'][-4:]}). Please confirm which is correct.")
    if kind == "coi_expired":
        return f"Your {coi} expired on {d['expiration']}. Please upload a current certificate."
    if kind == "coi_expiring_soon":
        return (f"Your {coi} expires on {d['expiration']}. We need coverage valid for at least "
                f"{config.COI_MIN_DAYS_REMAINING} days from today, so please upload the renewed certificate.")
    if kind == "coverage_below_minimum":
        return (f"Your {coi} shows general liability of ${d['limit']:,} per occurrence. Our minimum is "
                f"${config.MIN_GENERAL_LIABILITY_USD:,}. Please upload an updated certificate.")
    if kind == "name_mismatch":
        return (f"The legal name on your {LABEL[target]} (\"{d['document_value']}\") differs from your "
                f"profile (\"{d['profile_value']}\"). Please confirm your exact legal name.")
    if kind == "duns_mismatch":
        return (f"The DUNS number on your {LABEL['business_registration']} ({d['document_value']}) differs "
                f"from your profile ({d['profile_value']}). Please confirm the correct number.")
    return f.detail


def draft_emails(profile: dict, findings: list[Finding]) -> list[DraftEmail]:
    contacts = {c["role"]: c for c in profile.get("contacts", [])}
    contact = contacts.get("primary") or next(iter(contacts.values()), None)
    to = contact["email"] if contact else "(no contact on file)"
    first = contact["name"].split()[0] if contact and contact.get("name") else "there"
    name = profile["legal_name"]
    sign_off = f"Thank you,\nVendor Compliance\n{config.RETAILER_NAME}"

    emails = []
    requests = [f for f in findings if f.response == "draft_email" and not f.key.startswith("no_reply:")]
    if requests:
        items = "\n".join(f"{i}. {_request_line(f)}" for i, f in enumerate(requests, 1))
        n = len(requests)
        emails.append(DraftEmail(
            finding_keys=[f.key for f in requests],
            to=to,
            subject=f"{config.RETAILER_NAME} onboarding: {n} item{'s' if n > 1 else ''} needed for {name}",
            body=(f"Hi {first},\n\nThank you for starting supplier onboarding with {config.RETAILER_NAME}. "
                  f"To finish reviewing {name}'s profile, we need the following:\n\n{items}\n\n"
                  f"You can upload documents and update your profile in the supplier portal. "
                  f"Reply to this email if you have any questions.\n\n{sign_off}"),
        ))

    for f in findings:
        if f.key.startswith("no_reply:"):
            doc = f.key.split(":", 1)[1]
            emails.append(DraftEmail(
                finding_keys=[f.key],
                to=to,
                subject=f"Reminder: {LABEL[doc]} needed for {name}",
                body=(f"Hi {first},\n\nA quick reminder that we are still waiting on {name}'s {LABEL[doc]}. "
                      f"We can't complete onboarding until we receive it. Could you upload it this week, "
                      f"or let us know if you need more time?\n\n{sign_off}"),
            ))
    return emails
