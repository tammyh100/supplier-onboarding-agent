## 2026-12-09: System prompts fix date reasoning
- Without a system prompt, Claude treated an expired cert (2026-11-30) as a future renewal. It doesn't know today's date.
- Adding today's date + explicit rules flagged it as expired/high risk and blocked approval.
- The "say so instead of guessing" rule produced an Open questions section, so the guardrail worked.
- In production: calculate expiry in code (as my agent does); use the prompt for judgment and tone.

## 2026-12-11: Multi-turn conversations
- The API is stateless: "memory" is the message history my code resends each turn.
- Without the history, the follow-up email was generic. With it, Claude named the exact missing documents and the contact.
- PM implications: cost and latency grow each turn, the context window has limits, and what to remember is a product and privacy decision.

## 2026-12-11: Structured Data
- Structured output turned a messy email into usable fields (dates normalized, name conflict flagged).
- But Claude still picked a legal name from an informal email instead of deferring to the W-9, and mixed status into document names.
- Valid JSON ≠ correct data. Use fixed value lists and "unverified" states for fields that need a source of truth.

## 2026-12-11: Understanding my eval system
- Ran my evals (`python evals/run_evals.py --name baseline`). Six metrics: false-ready rate, problems caught, flag precision, status accuracy, extraction accuracy, email quality.
- False-ready rate is the percentage of problem suppliers that the system incorrectly marks as okay. Lower is better, and my target is 0%. It's the headline metric for my supplier onboarding agent because if the system marks a bad supplier as fine, the company could face legal and financial problems by moving forward with them. To keep it at 0%, I accept some false alarms: uncertain cases go to a human, since a quick review costs far less than a bad supplier.
- The answer key gives each test supplier a known right answer: expected status, expected findings, and expected extracted fields.
- Each supplier tests one situation: Cedar Ridge (formatting-only differences → should pass, tests false alarms), Sunrise Foods (LLC vs Inc → escalate), Blue Harbor (insurance expiring in 39 days → action needed).
- My agent has three outcomes: ready_for_agreement → action_needed → escalated. A graded response, not pass/fail.
- The evals use a fixed review date (2026-12-07), so expiry checks are reproducible. That's the fix for the "model doesn't know today's date" problem.