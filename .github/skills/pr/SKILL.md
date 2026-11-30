---
name: pr
description: "Use when writing a PR body."
---

Use this template for writing the PR body:

```markdown
## Summary

<diagram, diff-sketch, or tree>

## Evidence

- **Before:** <screenshot/output/failing test run>
  **After:** <screenshot/output/passing test run>

## Merge Danger

**Door:** <one-way or two-way>

<optional: description>

**Blast Radius:** <one-word description>

<optional: potential ramifications of merge>

## Risk Assessment

### Risk 1: <short_description>

#### Description: <long_description>

#### Controls:
* <control_1>
* <control_2>
* ...

#### Scores:
* Severity <severity_score>: <justification>
* Probability <probability_score>: <justification>
* Detectability <detectability_score>: <justification>

### Risk 2: ...
...

### Risk Summary

| Risk # | Severity | Probability | Detectability | Risk Level (Severity * (Probability + Detectability)) | Revalidation/reverification required |
| --- | --- | --- | --- | --- | --- |
| 1 | <severity> | <probability> | <detectability> | <risk_score> (<risk_level>) | <revalidation_level> |

**Maximum revalidation/reverification required:** <revalidation_level>
```

## Sections

Skip all preambles and keep prose brief. Use the domain language of the issue and
`docs/`.

### Summary

Pick the smallest view that makes the key point clear.

Options: pseudocode for logic, a call tree for runtime control flow, a component tree
for UI structure, a shallow file tree for file responsibility or a broad refactor,
Mermaid for interaction or data flow, a `diff` of one of these when the point is what
changes, or the whole block when most of it is new. Read
[summary-examples.md](summary-examples.md) only if you need an example of one.

#### Guidance

Place each visual next to the short text it supports. Keep only the calls, files, props,
states, and boundaries needed to answer the user's current question or the options to
resolve the current discussion point.

You may use one of these, you may use several, it is unlikely you will use all of them.
Use your judgement and don't overwhelm the user.

### Evidence

Concrete evidence that the change works. Show a before and after.

Screenshots are S-tier - when the environment is set up for it and the change is visual.

Execution-based evidence is A-tier. Test results, console output. Show the exact test
that now fails and passes, using pseudocode.

List the `lint-and-python-tests` and `workflow-tests` PR check results with the head SHA
they ran on, and any `WARN` or `SKIP` lines from `lint-and-python-tests`. Say which
checks are still pending or were not run; never present them as passing.

When the orchestrator agent prepared the PR, end Evidence with a **Process:** line: the
plan in one sentence (or "small change, planned inline"), the review it assessed, and
the plan and implementation revision counts.

### Merge Danger

Describe whether it's a one-way or two-way door. You can walk back through two-way
doors, but not one-way doors. A PR that is cheap to roll back is lower risk. Changes
that involve destructive actions or hard-to-reverse decisions are one-way doors.

The blast radius is the potential impact or scope of the changes introduced by this PR.
Consider all possibilities. Examples are layout shift, breakages for consumers, mobile
responsiveness, etc.

### Risk Assessment

Identify every material risk introduced by the change. For each risk, describe the
failure mode, list existing or proposed controls, and justify the severity, probability,
and detectability scores.

Score each axis from 1 (lowest) to 4 (highest). A higher detectability score means the
failure is harder to detect before it reaches a result.

Calculate each risk score as `Severity * (Probability + Detectability)`, which ranges
from 2 to 32, and name its level in the summary:

| Risk score | Risk level  |
| ---------- | ----------- |
| 20-32      | High Risk   |
| 8-19       | Medium Risk |
| 2-7        | Low Risk    |

For each risk, state the revalidation or reverification it requires, from lowest to
highest: None, Informal Functional Testing, Formal Functional Testing, CMS validation,
Full validation. Include the scope when it is not None. Below the summary table, give
the maximum level required across all risks.
