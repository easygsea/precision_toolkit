"""Tests for the pull request body check."""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".github/scripts/check_pr_body.py"
TEMPLATE = REPO_ROOT / ".github/pull_request_template.md"

HASH = "@"
GOOD_BODY = """@@ Issue

Closes @7

@@ Summary

```diff
 count_variants_by_size(vcf, strata)
+  skip records whose FILTER is not PASS when pass_only
```

@@ Merge Danger

**Door:** two-way

**Blast Radius:** count-variants-by-size users

@@ Risk Assessment

@@@ Risk 1: PASS records miscounted

@@@@ Scores:
* Severity 2: counts feed validation tables
* Probability 1: covered by tests
* Detectability 2: totals are visible

@@@ Risk 2: Missing output

Check the generated file against the expected counts.

@@@ Risk Summary

| Risk @ | Severity | Probability | Detectability | Risk Level | Revalidation |
| --- | --- | --- | --- | --- | --- |
| 1 | 2 | 1 | 2 | 6 (Low Risk) | None |
| 2 | 3 | 2 | 1 | 9 (Medium Risk) | Informal Functional Testing: utility outputs |

**Maximum revalidation/reverification required:** Informal Functional Testing
""".replace(HASH, "#")
LINK = "Closes @7".replace(HASH, "#")
PROSE = "Check the generated file against the expected counts."
SUMMARY_HEADER = next(
    line for line in GOOD_BODY.splitlines() if line.startswith("| Risk")
)
TEMPLATE_TEXT = TEMPLATE.read_text(encoding="utf-8")
TEMPLATE_HEADER = next(x for x in TEMPLATE_TEXT.splitlines() if x.startswith("| Risk "))
BOLD_HEADER = SUMMARY_HEADER.replace("| ", "| **").replace(" |", "** |")


def run_check(body: str, *args: str) -> subprocess.CompletedProcess:
    """Run the check script with ``body`` on standard input."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=body,
        capture_output=True,
        text=True,
        check=False,
    )


def edit(*changes: tuple[str, str]) -> str:
    """Return GOOD_BODY with each ``(old, new)`` replacement applied."""
    body = GOOD_BODY
    for old, new in changes:
        body = body.replace(old, new.replace(HASH, "#"))
    return body


@pytest.mark.parametrize(
    "body",
    [
        GOOD_BODY,
        *(
            edit((LINK, link))
            for link in [
                "Fixes @7",
                "Fixes: @7",
                "Closes org/repo#7",
                "RESOLVED: my-org/tool.kit#7",
                "Closes https://github.com/org/repo/issues/7",
            ]
        ),
        edit((SUMMARY_HEADER, TEMPLATE_HEADER)),
        edit((SUMMARY_HEADER, BOLD_HEADER)),
        edit(("#### Scores:", "| Axis | Score |\n| --- | --- |\n| Severity | 2 |\n")),
        edit(("utility outputs", r"A \| B")),
        edit(("utility outputs", r"A \\\| B")),
        edit(("|", "   |")),
        edit(("### Risk 2:", "#### **Risk** @2:")),
        edit(("### Risk 2:", "### Risk **@2**:")),
        edit((PROSE, "- ```md\n  @@@ Risk 3:\n  ```")),
        edit((PROSE, "> - ```md\n>   @@@ Risk 3:\n>   ```")),
        edit((PROSE, "| Failure | Control |\n| --- | --- |\n| Missing | Verify |")),
        edit(
            ("| 2 | 3 |", "2 | 3 |"),
            ("Informal Functional Testing: utility outputs |", "Full validation: x"),
            ("required:** Informal Functional Testing", "required:** Full validation"),
        ),
    ],
)
def test_bodies_that_follow_the_template_pass(body: str) -> None:
    """Accept every section, consistent scores, and the Markdown variants people use.

    The last row of a summary table may omit its outer pipes and still sets the maximum.
    """
    result = run_check(body)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (TEMPLATE_TEXT, "not filled in"),
        (edit(("## Summary", "## Overview")), "add a '## Summary' section"),
        (edit(("## Issue", "## Ticket")), "add a '## Issue' section"),
        (edit((LINK, "Closes @")), "Issue: link the issue"),
        (edit((LINK, "See @7")), "Issue: link the issue"),
        (edit(("**Door:** two-way", "**Door:** maybe")), "**Door:** one-way"),
        (edit(("two-way", "two-wayward")), "**Door:** one-way"),
        (edit(("Severity |", "SeverityWrong |")), "Severity, Probability"),
        (edit(("Revalidation |", "RevalidationWrong |")), "Severity, Probability"),
        (edit((PROSE, ""), ("### Risk Summary", "")), "risk 2: add a description"),
        (edit(("**Blast Radius:** count-variants-by-size users", "")), "Blast Radius"),
        (edit(("### Risk 2: Missing", "### Risk 3: Missing")), "risk 2"),
        (edit((PROSE, "<!-- TODO -->")), "risk 2: add a description"),
        (edit(("| 6 (Low Risk) |", "| 8 (Low Risk) |")), "Detectability) = 6"),
        (edit(("| 6 (Low Risk) |", "| 6 (Medium Risk) |")), "a score of 6 is Low"),
        (edit(("| 1 | 2 | 1 | 2 |", "| 1 | 5 | 1 | 2 |")), "each axis from 1 to 4"),
        (edit(("| 1 | 2 | 1 | 2 |", "| 1 | 0 | 1 | 2 |")), "each axis from 1 to 4"),
        (edit(("| None |", "| Some |")), "revalidation must start with one of"),
        (edit((": utility outputs", ":  ")), "risk 2: add a revalidation scope"),
        (
            edit(("required:** Informal Functional Testing", "required:** None")),
            "maximum revalidation is Informal Functional Testing, not None",
        ),
        (
            edit(("required:** Informal Functional Testing", "required:**\n\nNotes")),
            "state the maximum revalidation/reverification",
        ),
        (
            edit(("required:** Informal Functional Testing", "required:** Whatever")),
            "the maximum revalidation must be one of",
        ),
        (edit(("| --- " * 6 + "|", "| --- " * 5 + "|")), "add a risk summary table"),
        (edit((SUMMARY_HEADER, "| Item |")), "add a risk summary table"),
        (edit(("\n|", "\n    |")), "add a risk summary table"),
        (
            edit(
                ("Severity | Probability", "Probability | Severity"),
                ("2 | 1 | 2 | 6 (Low Risk)", "1 | 4 | 4 | 8 (Medium Risk)"),
            ),
            "Severity, Probability, Detectability",
        ),
        (edit(("utility outputs", r"A \\| B")), "risk row is not filled in"),
        (
            edit(
                (
                    "utility outputs |",
                    "utility outputs |\n| 3 | ? | ? | ? | ? (?) | ? |",
                )
            ),
            "risk row is not filled in: | 3 | ? | ? | ? | ? (?) | ? |",
        ),
        (edit(("| 2 | 3 |", "| 1 | 3 |")), "risk 1: duplicate summary row"),
        (edit(("### Risk 2:", "### Risk 1:")), "risk 1: duplicate heading"),
        (
            edit(
                ("| 2 | 3 | 2 | 1 | 9 (Medium Risk) | Informal", "| x | Informal"),
                ("required:** Informal Functional Testing", "required:** None"),
            ),
            "risk row is not filled in",
        ),
        (edit(("9 (Medium Risk)", "9%0A::warning::x (Medium Risk)")), "%250A"),
    ],
)
def test_departures_from_the_template_are_reported(body: str, message: str) -> None:
    """Each missing or inconsistent element is named in the output.

    Body text in a problem is escaped, so it cannot start a new workflow command.
    """
    result = run_check(body)
    assert result.returncode == 1
    assert message in result.stdout
    assert "\n::warning" not in result.stdout


@pytest.mark.parametrize(
    "example",
    [
        f"`{LINK}`",
        f"``example `{LINK}` here``",
        f"```md\n{LINK}\n```",
        f"- ~~~md\n  {LINK}\n  ~~~",
        f"> > ~~~md\n> > {LINK}\n> > ~~~~",
        f">     {LINK}",
        f"\t{LINK}",
        f"```\n## Issue\n{LINK}\n```",
    ],
)
def test_code_examples_do_not_link_issues(example: str) -> None:
    """Only a closing reference outside code counts."""
    assert run_check(edit((LINK, example))).returncode == 1
    assert run_check(edit((LINK, f"{example}\n\n{LINK}"))).returncode == 0


@pytest.mark.parametrize(
    "marker", ["---", "____", "-", "> -", "1.", "- [ ]", "```\n```", "> ```\n>\n> ```"]
)
def test_markdown_marker_cannot_describe_a_risk(marker: str) -> None:
    """Empty Markdown markers alone leave a risk undescribed."""
    result = run_check(edit((PROSE, marker)))
    assert result.returncode == 1
    assert "risk 2: add a description" in result.stdout


def test_omitted_risk_cannot_lower_maximum() -> None:
    """Every numbered risk must contribute to the maximum."""
    body = "\n".join(
        line for line in GOOD_BODY.splitlines() if not line.startswith("| 2")
    )
    result = run_check(body.replace("Informal Functional Testing", "None"))
    assert result.returncode == 1
    assert "risk 2: missing summary row" in result.stdout


def test_reads_body_from_a_file(tmp_path: Path) -> None:
    """The body can come from a file as well as standard input."""
    body = tmp_path / "body.md"
    body.write_text(GOOD_BODY, encoding="utf-8")
    assert run_check("", str(body)).returncode == 0
