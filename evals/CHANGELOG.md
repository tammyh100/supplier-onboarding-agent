# Eval changelog

Each version was scored with `python evals/run_evals.py --name vN` against the
16-supplier answer key (`evals/answer_key.json`), using the free rule-based
extractor. Scores for each version are in `evals/results/history.json`.

| Version | Change | False-ready | Problems caught | Flag precision | Extraction | Email quality |
| --- | --- | --- | --- | --- | --- | --- |
| v1 | First working version | 0% | 84.2% | 72.7% | 98.2% | 70.0% |
| v2 | Read US and long-form dates | 0% | 100% | 90.5% | 100% | 50.0% |
| v3 | Compare legal names ignoring case and punctuation | 0% | 100% | 100% | 100% | 45.5% |
| v4 | Rewrite email lines to use full document names and structured values | 0% | 100% | 100% | 100% | 100% |

## v1: first working version

Error analysis sorted the failures into three types:

1. **Dates in other formats (4 suppliers, 7 errors).** The date reader only
   understood `2027-06-10`. Certificates with `01/15/2027` or `June 10, 2027`
   were unreadable, so their expiry fields went to a human. That caused 4 false
   alarms and hid 3 real expiry problems.
2. **Legal names with different formatting (1 supplier, 2 errors).** "Cedar Ridge
   Home Goods, LLC" and "CEDAR RIDGE HOME GOODS LLC" were flagged as different
   names from "Cedar Ridge Home Goods LLC".
3. **Emails not naming the document (3 emails).** Some lines said "W-9" or
   "certificate" instead of the document's full name.

**Why false-ready stayed at 0% anyway:** the unreadable dates went to a
human instead of being guessed. The guardrail kept bad suppliers from slipping
through, but it cost the reviewer extra work. The fixes below remove that work
without weakening the guardrail.

## v2: read US and long-form dates

Fixed the most common failure type first. Recall went to 100% and the date
false alarms disappeared. The blurry Atlas Outdoor certificate still correctly
goes to a human, because its digits are garbled.

Email quality dropped from 70% to 50%. The emails didn't get worse: the agent
now catches 3 more expiry problems, so it drafts 3 more emails, and those
expiry lines had the naming problem from type 3.

## v3: compare legal names ignoring case and punctuation

Names are now compared after removing case, punctuation and extra spaces, but
the entity type is kept. "Sunrise Foods Inc." still does not match "Sunrise
Foods LLC", because those are different legal entities. Flag precision went to
100%.

(Email quality moved from 50% to 45.5% only because the Cedar Ridge
name-mismatch email no longer exists, which changed the denominator.)

## v4: rewrite email lines

Every request line now uses the document's full name, exactly as the supplier
sees it in the portal, and is built from structured values (dates, amounts)
instead of reworded text. Email quality went to 100%.

## Limits of these numbers

- **The rules were tuned on the same 16 suppliers they are scored on.** 100% here
  shows the fixes worked, not that the agent will score 100% on new documents.
  The next step is a held-out set: new suppliers written without looking at the
  code, scored once.
- The email checklist is automatic and checks facts and format, not tone. A human
  read of the drafts is still worth doing.
- The AI extractors were scored on 2026-12-07 (`scripts/compare_models.py`):
  Claude Haiku 5.5 and Sonnet 5.5 also scored 100% on every metric, so this
  set is too clean to tell the options apart. See the README's Model choice
  section and `evals/results/model_comparison.md`.
