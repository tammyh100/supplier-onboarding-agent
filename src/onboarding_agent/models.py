"""Data shapes shared across the agent. Every AI output is validated against these."""

from __future__ import annotations

from typing import Literal, Optional, Union

from pydantic import BaseModel, Field

FieldValue = Union[str, int, None]


class Evidence(BaseModel):
    """Where a value came from, so the reviewer can verify it in seconds."""

    document: str
    line_number: int
    line_text: str


class ExtractedField(BaseModel):
    name: str
    value: FieldValue = None
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: Optional[Evidence] = None
    note: Optional[str] = None


class ExtractedDocument(BaseModel):
    document: str
    fields: dict[str, ExtractedField]
    extractor: str  # "rules" or the model name

    def value(self, field: str, min_confidence: float = 0.0) -> FieldValue:
        f = self.fields.get(field)
        if f is None or f.confidence < min_confidence:
            return None
        return f.value


Severity = Literal["info", "action", "high"]
Response = Literal["draft_email", "escalate", "human_check", "none"]


class Finding(BaseModel):
    """One problem the agent found, with its defined response."""

    key: str  # stable id used by evals, e.g. "missing_document:w9"
    title: str
    detail: str
    severity: Severity
    response: Response
    reviewer_decides: str
    evidence: list[Evidence] = []
    data: dict = {}  # structured values (dates, amounts) for emails and the UI


class DraftEmail(BaseModel):
    finding_keys: list[str]
    to: str
    subject: str
    body: str
    status: Literal["draft"] = "draft"  # the agent can only ever produce drafts


Status = Literal["ready_for_agreement", "action_needed", "escalated"]


class Review(BaseModel):
    supplier_id: str
    legal_name: str
    review_date: str
    status: Status
    summary: str
    findings: list[Finding]
    emails: list[DraftEmail]
    extracted: dict[str, ExtractedDocument]
    extractor: str
    usage: dict = {}
