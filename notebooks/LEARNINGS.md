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

## 2026-12-13: Prompt Evaluation (applied to my agent)
- Prompt evals test the agent before launch: the tuned set shows it works, and the held-out set shows it generalizes to new formats and contradictions.
- Drift happens after launch and can't be prevented, only detected. Watch reviewer edit/discard rates and low-confidence rates, then turn new failures into eval cases and rerun old ones to catch regressions.
  
## 2026-12-13: A typical eval workflow (applied to my agent)
- The course's eval workflow uses Claude to score Claude's responses on a made-up eval dataset. That's model-based grading ("LLM-as-a-judge").
- My repo only uses code-based grading: exact matching against the answer key (statuses, findings, extracted values) and an automatic checklist for emails.
- Code grading fits anything with a right answer (dates, names, statuses): cheap, fast and consistent. Model grading fits qualities that need judgment (tone, clarity, helpfulness).
- Gap in my evals: my CHANGELOG notes the email checklist checks facts and format, not tone. A model-based judge could score whether follow-up emails are clear, polite and easy for a supplier to act on.
- Caveat: an LLM judge can be wrong or inconsistent too, so I'd spot-check its scores against my own judgment before trusting it.

## 2026-12-13: Generating test datasets (applied to my agent)
- My agent requests specific documents, so input types are fairly controlled. Hand-written test cases based on real experience (Fair Trade onboarding) give the most realistic coverage.
- Claude can generate test data cheaply and is useful for variation I might not think of: different templates, date/number formats, name variations, wrong or partial documents, boundary dates, adversarial text.
- Risk of hand-writing: if I write cases while knowing my rules, I'll write ones the agent passes. Held-out cases should be written without looking at the code.
- Plan for my held-out set: hand-write 6–8 key scenarios and their expected answers (never let Claude write the answer key), use Claude to generate variations, and include a few unexpected cases to test that the agent escalates instead of guessing.

## 2026-12-16: Tool descriptions are prompts (applied to my agent)
- When Claude needs something it can't do reliably itself (look up data, do exact math),
  it can request a tool. It only knows about the tool from its schema (name, description,
  inputs). It never sees the code.
- Claude doesn't run the tool. It sends a request back to my code, my code runs it,
  and I send the result back.
- A vague description breaks the agent quietly: Claude might pass the wrong date
  (e.g., a W-9 signature date instead of the insurance expiry) or skip the tool and guess.
- The PM/FDPM owns the description and works with the domain expert (the onboarding
  reviewer) to capture the real business rules, like insurance valid for 60+ days.
- A tool description is a prompt, so it gets evaluated like one: run the eval set,
  check failures, fix the description, re-run for regressions
- Next: once the tool is wired into the agent (session 7), add a multi-date test case.

## 2026-12-16: Why agents need a turn limit (applied to my agent)
- Tool-using agents loop until Claude stops asking for tools. I'd cap it
  at around 5 turns (my agent normally makes ~4 calls per supplier).
- Cost: every turn is another API call, and since the API is stateless, each
  call resends the whole conversation, so cost increases with each turn.
- Getting stuck: Claude can get stuck in a loop, for example retrying a tool
  that keeps returning an error, and never reach an answer.
- Runaway actions: my agent only validates information and drafts emails for
  a human to approve. If a future version could take actions like sending
  emails, no limit could mean a supplier gets spammed with endless emails.
- Warning sign: hitting the cap means something is wrong with the processing,
  so the agent stops and routes that supplier to a reviewer.

  ## 2026-12-16: Setting when a human steps in (applied to my agent)
- My run_certificate_check tool sends unreadable and expired certificates
  to a human to review. Valid ones need no review.
- For certificates expiring soon, I as the PM would work with the operator
  to set thresholds: an early reminder to start the renewal, and a later one
  closer to expiry for more consequential actions with the supplier.
- Too early and reviewers get alerts they learn to ignore; too late and a
  supplier could ship uninsured.
- The thresholds would live in config.py so the operator can change them
  without changing code.
- Tests prove the code applies the thresholds correctly. Whether they're the
  right numbers shows up in use: how often reviewers dismiss alerts, and
  whether any certificates expire unnoticed.