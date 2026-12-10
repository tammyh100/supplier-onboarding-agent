## 2026-12-09: System prompts fix date reasoning
- Without a system prompt, Claude treated an expired cert (2026-11-30) as a future renewal. It doesn't know today's date.
- Adding today's date + explicit rules flagged it as expired/high risk and blocked approval.
- The "say so instead of guessing" rule produced an Open questions section, so the guardrail worked.
- In production: calculate expiry in code (as my agent does); use the prompt for judgment and tone.