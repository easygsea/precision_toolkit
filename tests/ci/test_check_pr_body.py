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
ISSUE = "#7"
CLOSING_LINK = f"Closes {ISSUE}"


def run_check(body: str) -> subprocess.CompletedProcess:
    """Run the check script with ``body`` on standard input."""
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=body,
        capture_output=True,
        text=True,
        check=False,
    )


def test_complete_body_passes() -> None:
    """A body with every section and consistent risk scores passes."""
    result = run_check(GOOD_BODY)
    assert result.returncode == 0, result.stdout


def test_optional_outer_pipes_preserve_risk_rows() -> None:
    """The highest risk still counts when the last row omits its outer pipes."""
    body = GOOD_BODY.replace("| 2 | 3 |", "2 | 3 |").replace(
        "Informal Functional Testing: utility outputs |", "Full validation: outputs"
    )
    result = run_check(body.replace("Informal Functional Testing", "None"))
    assert result.returncode == 1
    assert "maximum revalidation is Full validation, not None" in result.stdout
    assert (
        run_check(
            body.replace("Informal Functional Testing", "Full validation")
        ).returncode
        == 0
    )


def test_unfilled_template_fails() -> None:
    """The template as GitHub pre-fills it is not a finished description."""
    result = run_check(TEMPLATE.read_text(encoding="utf-8"))
    assert result.returncode == 1
    assert "not filled in" in result.stdout


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("## Summary", "## Overview"), "add a '## Summary' section"),
        (("## Issue", "## Ticket"), "add a '## Issue' section"),
        ((CLOSING_LINK, CLOSING_LINK.removesuffix("7")), "Issue: link the issue"),
        ((CLOSING_LINK, f"See {ISSUE}"), "Issue: link the issue"),
        (("**Door:** two-way", "**Door:** maybe"), "**Door:** one-way"),
        (("**Blast Radius:** count-variants-by-size users", ""), "Blast Radius"),
        (
            (
                "**Door:** two-way\n\n**Blast Radius:** count-variants-by-size users",
                "**Blast Radius:**   \n\n**Door:** two-way",
            ),
            "Blast Radius",
        ),
        (("### Risk 2: Missing output", "### Risk 3: Missing output"), "risk 2"),
        (
            ("Check the generated file against the expected counts.", "<!-- TODO -->"),
            "risk 2",
        ),
        (("| 6 (Low Risk) |", "| 8 (Low Risk) |"), "(Probability + Detectability) = 6"),
        (("| 6 (Low Risk) |", "| 6 (Medium Risk) |"), "a score of 6 is Low Risk"),
        (("| 1 | 2 | 1 | 2 |", "| 1 | 5 | 1 | 2 |"), "score each axis from 1 to 4"),
        (("| 1 | 2 | 1 | 2 |", "| 1 | 0 | 1 | 2 |"), "score each axis from 1 to 4"),
        (("| None |", "| Some |"), "revalidation must start with one of"),
        ((": utility outputs", ""), "risk 2: add a revalidation scope"),
        ((": utility outputs", ":   "), "risk 2: add a revalidation scope"),
        (
            ("required:** Informal Functional Testing", "required:** None"),
            "maximum revalidation is Informal Functional Testing, not None",
        ),
        (
            ("required:** Informal Functional Testing", "required:**\n\nNotes"),
            "state the maximum revalidation/reverification",
        ),
        (
            ("required:** Informal Functional Testing", "required:** Whatever"),
            "the maximum revalidation must be one of",
        ),
    ],
)
def test_departures_from_the_template_are_reported(
    change: tuple[str, str], message: str
) -> None:
    """Each missing or inconsistent element is named in the output."""
    result = run_check(GOOD_BODY.replace(*change))
    assert result.returncode == 1
    assert message in result.stdout


@pytest.mark.parametrize(
    "link",
    [
        f"Fixes {ISSUE}",
        f"Fixes: {ISSUE}",
        f"Closes org/repo{ISSUE}",
        f"RESOLVED: my-org/tool.kit{ISSUE}",
        f"resolves {ISSUE}",
        "Closes https://github.com/org/repo/issues/7",
    ],
)
def test_issue_accepts_github_closing_keywords(link: str) -> None:
    """Any closing keyword GitHub recognises links the issue."""
    result = run_check(GOOD_BODY.replace(CLOSING_LINK, link))
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "row",
    [
        "| ? | ? | ? | ? | ? (?) | ? |",
        "| 3 | ? | ? | ? | ? (?) | ? |",
        "| three | 1 | 1 | 1 | 2 (Low Risk) | None |",
        "| 3 | 1 | 1 | 1 | 2 (Low Risk) |",
    ],
)
def test_unfinished_rows_after_a_valid_row_fail(row: str) -> None:
    """A row with a missing or nonnumeric cell fails even beside valid rows."""
    last = "utility outputs |"
    result = run_check(GOOD_BODY.replace(last, f"{last}\n{row}", 1))
    assert result.returncode == 1
    assert f"risk row is not filled in: {row}" in result.stdout


@pytest.mark.parametrize("width", [2, 7])
def test_summary_separator_matches_header(width: int) -> None:
    """A separator with the wrong cell count breaks the Markdown table."""
    body = GOOD_BODY.replace("| --- " * 6 + "|", "| --- " * width + "|")
    result = run_check(body)
    assert result.returncode == 1
    assert "risk summary table" in result.stdout


def test_other_tables_in_the_risk_assessment_are_not_risk_rows() -> None:
    """A per-risk score table is not read as rows of the risk summary."""
    scores = (
        "| Axis | Score | Justification |\n"
        "| --- | --- | --- |\n"
        "| Severity | 2 | minor |\n"
        "| Probability | 1 | covered by tests |\n"
    )
    body = GOOD_BODY.replace("#### Scores:", scores)
    result = run_check(body)
    assert result.returncode == 0, result.stdout


def test_template_risk_columns_pass() -> None:
    """Accept the full column labels used by the PR template."""
    header = next(
        line
        for line in TEMPLATE.read_text(encoding="utf-8").splitlines()
        if line.startswith("| Risk ")
    )
    short = next(line for line in GOOD_BODY.splitlines() if line.startswith("| Risk "))
    result = run_check(GOOD_BODY.replace(short, header))
    assert result.returncode == 0, result.stdout


def test_bold_risk_summary_header_passes() -> None:
    """A summary table whose header cells are bold is still the summary table."""
    short = next(line for line in GOOD_BODY.splitlines() if line.startswith("| Risk "))
    cells = [cell.strip() for cell in short.strip("|").split("|")]
    bold = "| " + " | ".join(f"**{cell}**" for cell in cells) + " |"
    result = run_check(GOOD_BODY.replace(short, bold))
    assert result.returncode == 0, result.stdout


def test_reordered_risk_axes_fail() -> None:
    """A high risk must not pass as medium when severity and probability swap."""
    body = GOOD_BODY.replace("Severity | Probability", "Probability | Severity")
    body = body.replace("2 | 1 | 2 | 6 (Low Risk)", "1 | 4 | 4 | 8 (Medium Risk)")
    result = run_check(body)
    assert result.returncode == 1
    assert "Severity, Probability, Detectability" in result.stdout


def test_missing_risk_summary_table_fails() -> None:
    """A Risk Assessment with no risk summary table is reported."""
    body = GOOD_BODY.replace("| Risk @ |".replace(HASH, "#"), "| Item |")
    result = run_check(body)
    assert result.returncode == 1
    assert "add a risk summary table" in result.stdout


def test_reads_body_from_a_file(tmp_path: Path) -> None:
    """The body can come from a file as well as standard input."""
    body = tmp_path / "body.md"
    body.write_text(GOOD_BODY, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(body)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ("scope", "valid"),
    [(r"A \| B", True), (r"A \\| B", False), (r"A \\\| B", True), ("A | B", False)],
)
def test_risk_pipe(scope: str, valid: bool) -> None:
    """Only an odd number of backslashes escapes a table delimiter."""
    result = run_check(GOOD_BODY.replace("utility outputs", scope))
    assert result.returncode == (0 if valid else 1), result.stdout


@pytest.mark.parametrize(
    "example",
    [
        f"`{CLOSING_LINK}`",
        f"``example `{CLOSING_LINK}` here``",
        f"```md\n{CLOSING_LINK}\n```",
        f"~~~~\n{CLOSING_LINK}\n~~~~",
        f"- ~~~md\n  {CLOSING_LINK}\n  ~~~",
        f"> ~~~\n> {CLOSING_LINK}\n> ~~~",
        f"> ```md\n> {CLOSING_LINK}",
        f"> > ~~~md\n> > {CLOSING_LINK}\n> > ~~~~",
        f">     {CLOSING_LINK}",
        f"    {CLOSING_LINK}",
        f"\t{CLOSING_LINK}",
        f"Example:\n\n    first line\n    {CLOSING_LINK}",
        f"```\n## Issue\n{CLOSING_LINK}\n```",
    ],
)
def test_code_examples_do_not_link_issues(example: str) -> None:
    """Only a closing reference outside code counts."""
    assert run_check(GOOD_BODY.replace(CLOSING_LINK, example)).returncode == 1
    result = run_check(GOOD_BODY.replace(CLOSING_LINK, f"{example}\n\n{CLOSING_LINK}"))
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("indent", ["    ", "\t", "  \t", "   "])
def test_risk_table_indentation(indent: str) -> None:
    """Only a rendered Markdown table can satisfy the risk summary requirement."""
    body = "\n".join(
        indent + line if line.startswith("|") else line
        for line in GOOD_BODY.splitlines()
    )
    result = run_check(body)
    if indent == "   ":
        assert result.returncode == 0, result.stdout
    else:
        assert result.returncode == 1
        assert "add a risk summary table" in result.stdout


@pytest.mark.parametrize(
    "heading",
    [
        "### Risk 2:",
        "### Risk @2:",
        "#### Risk 2:",
        "### **Risk 2:**",
        "### __Risk 2__",
        "### **Risk** 2:",
        "### Risk **@2**:",
    ],
)
def test_omitted_risk_cannot_lower_maximum(heading: str) -> None:
    """Every numbered risk must contribute to the maximum."""
    complete = GOOD_BODY.replace("### Risk 2:", heading.replace(HASH, "#"))
    assert run_check(complete).returncode == 0
    body = "\n".join(
        line for line in complete.splitlines() if not line.startswith("| 2 |")
    )
    result = run_check(body.replace("Informal Functional Testing", "None"))
    assert result.returncode == 1
    assert "risk 2: missing summary row" in result.stdout


@pytest.mark.parametrize(
    ("original", "duplicate", "message"),
    [
        ("| 2 | 3 |", "| 1 | 3 |", "duplicate summary row"),
        ("### Risk 2:", "### Risk 1:", "duplicate heading"),
    ],
)
def test_duplicate_risk_numbers_fail(
    original: str, duplicate: str, message: str
) -> None:
    """Risk headings and summary rows must each be unique."""
    result = run_check(GOOD_BODY.replace(original, duplicate))
    assert result.returncode == 1
    assert f"risk 1: {message}" in result.stdout


@pytest.mark.parametrize(
    ("opening", "indent"),
    [("- ```", "  "), ("1. ~~~", "   "), ("> - ```", ">   "), ("- [ ] ~~~", "  ")],
)
def test_list_fence_preserves_following_sections(opening: str, indent: str) -> None:
    """Code in a list item cannot hide the risk summary or introduce a risk."""
    block = f"{opening}md\n{indent}@@@ Risk 3:\n{indent}{opening[-3:]}".replace(
        HASH, "#"
    )
    result = run_check(
        GOOD_BODY.replace(
            "Check the generated file against the expected counts.", block
        )
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "rule",
    [
        "---",
        "  * * *",
        "____",
        "-",
        "*",
        "+",
        ">",
        "> -",
        "1.",
        "2)",
        "- [ ]",
        "```\n```",
        "~~~md\n   \n~~~",
        "> ```\n>\n> ```",
        "- ~~~\n  ~~~",
    ],
)
def test_markdown_marker_cannot_describe_a_risk(rule: str) -> None:
    """Empty Markdown markers alone leave a risk undescribed."""
    body = GOOD_BODY.replace(
        "Check the generated file against the expected counts.", rule
    )
    result = run_check(body)
    assert result.returncode == 1
    assert "risk 2: add a description" in result.stdout


@pytest.mark.parametrize("outer", ["|", ""])
def test_table_only_description(outer: str) -> None:
    """A populated detail table describes a risk, an empty table does not."""
    header = f"{outer} Failure | Control {outer}\n{outer} --- | --- {outer}"
    detail = f"{header}\n{outer} Missing file | Verify counts {outer}"
    prose = "Check the generated file against the expected counts."
    assert run_check(GOOD_BODY.replace(prose, header)).returncode == 1
    result = run_check(GOOD_BODY.replace(prose, detail))
    assert result.returncode == 0, result.stdout


def test_summary_rows_cannot_describe_a_risk() -> None:
    """A summary without a heading or outer pipes still only supplies scores."""
    body = GOOD_BODY.replace(
        "Check the generated file against the expected counts.", ""
    )
    body = body.replace("### Risk Summary", "")
    result = run_check("\n".join(line.strip("|") for line in body.splitlines()))
    assert result.returncode == 1
    assert "risk 2: add a description" in result.stdout


def test_problems_escape_workflow_commands() -> None:
    """Body text in a problem cannot add lines or decode in the annotation."""
    body = GOOD_BODY.replace("9 (Medium Risk)", "9%0A::warning::x (Medium Risk)")
    result = run_check(body)
    assert result.returncode == 1
    assert "%250A" in result.stdout
    assert "\n::warning" not in result.stdout
