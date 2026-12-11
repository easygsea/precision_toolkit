## Issue

<!-- Link the GitHub issue that specifies this change. -->

Closes #

## Summary

<!-- The smallest view that makes the change clear: pseudocode, a call tree, a shallow
file tree, Mermaid, or a diff of one of these. -->

## Evidence

<!-- Before and after: the test that failed and now passes, or the output that changed.
List the lint-and-python-tests and workflow-tests results with the head SHA they ran
on, any WARN or SKIP lines, and anything not run. -->

**Before:**

**After:**

## Merge Danger

<!-- Two-way doors are cheap to roll back; destructive or hard-to-reverse changes are
one-way. -->

**Door:** two-way

**Blast Radius:**

## Risk Assessment

<!-- One subsection per material risk: the failure mode, its controls, and Severity,
Probability and Detectability scores from 1 to 4 with a justification each (higher
Detectability means harder to detect). Risk score = Severity * (Probability +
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
