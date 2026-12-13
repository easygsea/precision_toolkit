## Issue

<!-- Add the issue number after #. Keep this line unindented and outside code. -->

Closes #

## Summary

<!-- The smallest view that makes the change clear: pseudocode, a call tree, a shallow
file tree, Mermaid, or a diff of one of these. -->

## Merge Danger

<!-- Use only "one-way" or "two-way" on the Door line. Choose one-way for destructive
or hard-to-reverse changes. Describe the blast radius on the same line as its label. -->

**Door:** two-way

**Blast Radius:**

## Risk Assessment

<!-- Give each material risk one numbered heading and one matching summary row.
Keep the column names and order shown. Describe the failure mode and its controls
under each risk heading, separately from the summary table.
Score Severity, Probability and Detectability from 1 to 4 and justify each score.
Higher Detectability means harder to detect. Risk score = Severity * (Probability +
Detectability): 20-32 High Risk, 8-19 Medium Risk, 2-7 Low Risk. Revalidation, lowest
to highest: None, Informal Functional Testing, Formal Functional Testing, CMS
validation, Full validation; add the scope when it is not None. Check this body with
.github/scripts/check_pr_body.py. -->

### Risk 1:

### Risk Summary

| Risk # | Severity | Probability | Detectability | Risk Level (Severity * (Probability + Detectability)) | Revalidation/reverification required |
| ------ | -------- | ----------- | ------------- | ----------------------------------------------------- | ------------------------------------ |
| 1      | ?        | ?           | ?             | ? (?)                                                 | ?                                    |

**Maximum revalidation/reverification required:**

## Reviewer Checklist

- [ ] The change meets the acceptance criteria and stays within scope.
- [ ] The implementation and tests are consistent with repository standards.
- [ ] Test results, failures, skips, and validation evidence have been reviewed.
- [ ] Risks, clinical impact, and required approvals have been considered.
- [ ] The current PR commit has been reviewed and outstanding feedback addressed.
