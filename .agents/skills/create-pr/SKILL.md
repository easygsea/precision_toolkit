---
name: create-pr
description: Prepare PRs.
---

Verify base, issue criteria, committed diff and HEAD checks. Report gaps and clinical
uncertainty. Preserve edits and checkboxes.

`uv run python .github/scripts/create_pr.py` renders JSON stdin or checks Markdown
files.

```
["#7","summary","two-way","impact",[["failure, controls, score reasons",1,2,3,"None"]]]
```

Hard reversals use one-way. Severity, probability, detection difficulty (1–4), then None
or Informal Functional Testing, Formal Functional Testing, CMS validation or Full
validation with `: scope`.

Publish validated drafts only on request. Recheck edits. Default draft. Verify body,
base and SHA. Return path or URL.
