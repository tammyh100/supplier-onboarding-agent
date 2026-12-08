"""Demo settings for the fictional retailer, Northpoint Retail.

These thresholds are illustrative demo values, not any real retailer's rules.
Change them here; every check reads from this one file.
"""

import os
from datetime import date

RETAILER_NAME = "Northpoint Retail"

# Fixed so demo results are repeatable. Override with REVIEW_DATE=YYYY-MM-DD.
REVIEW_DATE = date.fromisoformat(os.environ.get("REVIEW_DATE", "2026-12-07"))

# Insurance
MIN_GENERAL_LIABILITY_USD = 1_000_000
COI_MIN_DAYS_REMAINING = 60  # COI must expire at least this many days after review

# Follow-ups
REMINDER_AFTER_DAYS = 7  # draft one reminder if no reply after this many days

# Extraction: fields below this confidence go to a human instead of being used
MIN_CONFIDENCE = 0.8

# Documents every supplier must provide
REQUIRED_DOCUMENTS = ["business_registration", "w9", "coi", "bank_letter"]
REQUIRED_CONTACT_ROLES = ["primary", "finance"]

DOCUMENT_LABELS = {
    "business_registration": "business registration",
    "w9": "W-9 form",
    "coi": "certificate of insurance (COI)",
    "bank_letter": "bank verification letter",
}

# AI models (used only when ANTHROPIC_API_KEY is set)
SMALL_MODEL = os.environ.get("SMALL_MODEL", "claude-haiku-5-5")
LARGE_MODEL = os.environ.get("LARGE_MODEL", "claude-sonnet-5-5")

# Price per million tokens (USD), for the model comparison's cost column.
# Standard API list prices as of 2026-12-07, from
# https://platform.claude.com/docs/en/about-claude/pricing
# (Haiku 5.5 price is for prompts up to 100,000 tokens; ours are far smaller.)
# Check that page again before quoting costs; prices change.
MODEL_PRICES_PER_MTOK = {
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
}
