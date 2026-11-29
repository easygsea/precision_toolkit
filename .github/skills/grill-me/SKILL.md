---
name: grill-me
description: "Use when the user asks to grill an idea, refine a GitHub issue or CDI ticket, or clarify unclear requirements and validation before implementation."
---

# Grill Me

Turn an idea, GitHub issue, or CDI ticket into an agreed, testable specification
through a focused conversation. Do not implement the change during this process.

1. Read the issue or available context and inspect relevant repository code,
   tests, and documentation. Find repository facts yourself instead of asking the
   user for information you can look up. Identify decisions that need a human,
   especially clinical behavior, metric definitions, validation, and risk.
2. Ask the user the unresolved questions whose answers do not depend on other
   outstanding decisions. Group related questions into a manageable round, offer
   a recommendation and alternatives when useful, and explain consequential
   tradeoffs. Wait for answers before asking follow-up questions that depend on
   them. Do not assume unanswered decisions are approved.
3. Repeat until the behavior, scope, constraints, risks, and validation are clear
   enough for the change. Scale the depth of the interview to the uncertainty
   and impact; a small documentation change needs fewer questions than a change
   affecting clinical results. Use an existing GitHub issue or CDI ticket as the
   identifier; never invent one or require both.
4. Summarize the proposed specification using the form's fields, aligned with the PR
    skill's concepts:
    - **Summary:** problem, intended behavior, and decisions.
    - **Acceptance criteria:** observable outcomes.
    - **Evidence - validation plan:** planned checks, independent expected results,
       and required clinical validation. Distinguish existing evidence from planned
       evidence; actual results belong in the PR.
    - **Test seams - confirmed:** for behavior changes, the test boundaries the
       user confirmed, with what each catches and misses. Leave proposals the
       user has not confirmed out of this field and list them as open questions.
    - **Scope and constraints:** affected behavior, exclusions, dependencies, and
       known files or modules.
    - **Potential impact:** the appropriate issue-form category, or unknown.
    - **Merge danger - preliminary:** expected reversibility and blast radius.
    - **Risk assessment - preliminary:** anticipated failure modes, controls, and
       possible revalidation or reverification needs.
   - **Identifier:** the GitHub issue number or CDI ticket; include both only
       when both are available.

    Record unresolved questions as such. Reassess merge danger and risks for the
    actual change in the PR; the `pr` skill remains authoritative for PR content.
    For test-first work, follow the `tdd` skill and confirm the test boundaries
    with the user before writing tests. Do not include patient identifiers,
    credentials, or other sensitive data.
5. Ask the user to confirm the summary. If the user requests changes, resolve
   them and ask again. Only after confirmation, prepare an update to the existing
   issue or ticket. Publish or modify it only when authorized and available;
   otherwise, provide the approved text for the user to add. Do not label work
   ready, assign an agent, or begin implementation without authorization.

If the user cannot resolve a material clinical or validation decision, record it
as a blocker rather than treating a proposed answer as an approved requirement.
