"""Check that a pull request body follows the team template.

The body needs Issue, Summary, Merge Danger and Risk Assessment sections, an
issue linked with a GitHub closing keyword such as ``Closes #7``, a door and blast
radius, and a risk summary table whose scores follow
``Severity * (Probability + Detectability)`` with each axis scored 1 to 4.

Usage:
    gh pr view <pr> --json body --jq .body | python .github/scripts/check_pr_body.py
    python .github/scripts/check_pr_body.py BODY.md

Exits 0 when the body passes and 1 with one line per problem otherwise.
"""

import argparse
import re
import sys
from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from check_summary import annotation

SECTIONS = ("Issue", "Summary", "Merge Danger", "Risk Assessment")
REVALIDATION_LEVELS = (
    "None",
    "Informal Functional Testing",
    "Formal Functional Testing",
    "CMS validation",
    "Full validation",
)
RISK_LEVELS = ((20, "High Risk"), (8, "Medium Risk"), (2, "Low Risk"))
AXIS_RANGE = range(1, 5)
RISK_COLUMNS = 6
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
QUOTE_PREFIX = re.compile(r"^(?: {0,3}>[ \t]?)+")
THEMATIC_BREAK = re.compile(r"([-*_])(?:[ \t]*\1){2,}")
LIST_PREFIX = re.compile(
    r"^ {0,3}(?:[-*+]|[0-9]{1,9}[.)])(?:[ \t]+|$)(?:\[[ xX]\](?:[ \t]+|$))?"
)
# The first header cell of the risk summary table; other tables, such as per-risk
# score tables, are not risk rows.
RISK_HEADER = re.compile(r"^Risk\s*#", re.IGNORECASE)
SCORE_CELL = re.compile(r"^(\d+)\s*\(([^)]+)\)$")
CLOSING_LINK = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+"
    r"(?:(?:[\w-]+/[\w.-]+)?#|https://github\.com/[\w.-]+/[\w.-]+/issues/)\d+\b",
    re.IGNORECASE,
)
MAXIMUM = re.compile(
    r"\*\*Maximum revalidation/reverification required:\*\*[ \t]*(\S.*)"
)


@dataclass(frozen=True)
class RiskRow:
    """One row of the risk summary table."""

    number: int
    severity: int
    probability: int
    detectability: int
    score: int
    level: str
    revalidation: str


def strip_comments(body: str) -> str:
    """Return ``body`` without HTML comments left over from the template."""
    return re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)


def mask_fences(body: str) -> str:
    """Keep code examples as section content without parsing their Markdown."""
    lines = []
    fence = ""
    fence_depth = 0
    for line in body.splitlines():
        quote = QUOTE_PREFIX.match(line)
        depth = quote[0].count(">") if quote else 0
        content = line[quote.end() :] if quote else line
        # A quoted fence ends at the end of its blockquote, even without a closer.
        if depth < fence_depth:
            fence = ""
        if fence:
            marker = content.strip()
            if (
                depth == fence_depth
                and marker.startswith(fence)
                and not marker.strip(fence[0])
            ):
                fence = ""
            elif marker:
                lines[-1] = "[code block]"
        elif match := re.match(r"^ {0,3}(`{3,}|~{3,})", LIST_PREFIX.sub("", content)):
            fence = match[1]
            fence_depth = depth
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def has_closing_link(issue: str) -> bool:
    """Ignore indented code blocks and inline code spans."""
    issue = "\n".join(QUOTE_PREFIX.sub("", line) for line in issue.splitlines())
    issue = re.sub(r"(?m)^(?: {4}| {0,3}\t).*", "[code]", issue)
    prose = re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", "[code]", issue, flags=re.DOTALL)
    return bool(CLOSING_LINK.search(prose))


def section(body: str, name: str) -> str | None:
    """Return the text under the ``## name`` heading, or None when absent."""
    match = re.search(
        rf"^##[ \t]+{re.escape(name)}[ \t]*$(.*?)(?=^##\s|\Z)",
        body,
        re.MULTILINE | re.DOTALL,
    )
    return match.group(1).rstrip() if match else None


def risk_level(score: int) -> str:
    """Return the named level for a risk score."""
    return next(name for floor, name in RISK_LEVELS if score >= floor)


def table_cells(line: str) -> list[str]:
    """Split on unescaped pipes, allowing optional outer delimiters."""
    line = line.strip().removeprefix("|")
    cells = []
    start = 0
    # Consume escape pairs first so only an odd backslash count escapes a pipe.
    for match in re.finditer(r"\\.|\|", line):
        if match[0] == "|":
            cells.append(line[start : match.start()].strip())
            start = match.end()
    if start < len(line):
        cells.append(line[start:].strip())
    return cells


def tables(
    text: str, *, summary: bool = True
) -> list[tuple[list[str], list[list[str]]]]:
    """Keep each summary or detail table's header together with its body rows."""
    found: list[tuple[list[str], list[list[str]]]] = []
    rows: list[list[str]] | None = None
    header: list[str] = []
    for line in text.splitlines():
        if "|" not in line or re.match(r"^(?: {4}| {0,3}\t)", line):
            rows = None
            header = []
            continue
        cells = table_cells(line)
        if all(SEPARATOR_CELL.match(c) for c in cells):
            rows = None
            if (
                header
                and len(cells) == len(header)
                and bool(RISK_HEADER.match(header[0].strip("*_"))) == summary
            ):
                rows = []
                found.append((header, rows))
            continue
        if rows is not None:
            rows.append(cells)
        else:
            header = cells
    return found


def parse_rows(risks: str) -> tuple[list[RiskRow], list[str]]:
    """Return the risk summary rows and any rows that could not be parsed."""
    rows, problems = [], []
    body = []
    for header, records in tables(risks):
        columns = [cell.strip("*_").casefold() for cell in header]
        if (
            len(columns) != RISK_COLUMNS
            or columns[1:4] != ["severity", "probability", "detectability"]
            or not columns[4].startswith("risk level")
            or not columns[5].startswith("revalidation")
        ):
            problems.append(
                "Risk summary columns must be Risk #, Severity, Probability, "
                "Detectability, Risk Level, Revalidation in that order"
            )
            continue
        body.extend(records)
    for cells in body:
        line = "| " + " | ".join(cells) + " |"
        score = SCORE_CELL.match(cells[4]) if len(cells) == RISK_COLUMNS else None
        if not score or not all(c.isdigit() for c in cells[:4]):
            problems.append(f"risk row is not filled in: {line}")
            continue
        number, severity, probability, detectability = (int(c) for c in cells[:4])
        rows.append(
            RiskRow(
                number,
                severity,
                probability,
                detectability,
                int(score.group(1)),
                score.group(2).strip(),
                cells[5],
            )
        )
    return rows, problems


def check_row(row: RiskRow) -> list[str]:
    """Return the problems with one risk summary row."""
    problems = []
    axes = (row.severity, row.probability, row.detectability)
    axes_valid = all(axis in AXIS_RANGE for axis in axes)
    if not axes_valid:
        problems.append(f"risk {row.number}: score each axis from 1 to 4")
    expected = row.severity * (row.probability + row.detectability)
    if row.score != expected:
        problems.append(
            f"risk {row.number}: score is {row.score}, but Severity * "
            f"(Probability + Detectability) = {expected}"
        )
    if axes_valid and row.level.casefold() != risk_level(expected).casefold():
        problems.append(
            f"risk {row.number}: a score of {expected} is {risk_level(expected)}"
        )
    level, _, scope = row.revalidation.partition(":")
    level = level.strip()
    if level not in REVALIDATION_LEVELS:
        problems.append(
            f"risk {row.number}: revalidation must start with one of "
            + ", ".join(REVALIDATION_LEVELS)
        )
    elif level != "None" and not scope.strip():
        problems.append(f"risk {row.number}: add a revalidation scope after '{level}:'")
    return problems


def description_text(line: str) -> str:
    """Remove nested blockquote, list and task markers before checking for prose."""
    line = line.strip()
    while line:
        content = LIST_PREFIX.sub("", QUOTE_PREFIX.sub("", line)).lstrip()
        if content == line:
            break
        line = content
    return line


def has_description(detail: str) -> bool:
    """Accept prose or populated detail rows, excluding the risk summary."""
    for pipes, group in groupby(detail.splitlines(), key=lambda line: "|" in line):
        lines = list(group)
        if pipes and any(
            all(SEPARATOR_CELL.match(c) for c in table_cells(line)) for line in lines
        ):
            if any(
                any(row)
                for _, rows in tables("\n".join(lines), summary=False)
                for row in rows
            ):
                return True
            continue
        if any(
            line
            and not line.startswith(("#", "|", "**Maximum"))
            and not THEMATIC_BREAK.fullmatch(line)
            for line in map(description_text, lines)
        ):
            return True
    return False


def check_risk_sections(text: str, rows: list[RiskRow]) -> list[str]:
    """Require a one-to-one match between described risks and summary rows."""
    headings: Counter[int] = Counter()
    described = set()
    # Normalize numbered headings only. Keep nested detail headings such as
    # "#### Scores" inside the risk they describe.
    text = re.sub(
        r"^ {0,3}#{3,6}[ \t]+[*_]*Risk[*_]*[ \t]+[*_]*#?[ \t]*[*_]*(\d+)[*_]*\b",
        r"### Risk \1",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    for block in re.split(r"^###[ \t]+", text, flags=re.MULTILINE)[1:]:
        title, _, detail = block.partition("\n")
        if match := re.match(r"Risk\s+(\d+)\b", title, re.IGNORECASE):
            number = int(match[1])
            headings[number] += 1
            if has_description(detail):
                described.add(number)

    counts = Counter(row.number for row in rows)
    problems = []
    for number in sorted(headings.keys() | counts.keys()):
        if headings[number] > 1:
            problems.append(f"risk {number}: duplicate heading")
        if number not in described:
            problems.append(
                f"risk {number}: add a description under '### Risk {number}:'"
            )
        if not counts[number]:
            problems.append(f"risk {number}: missing summary row")
        elif counts[number] > 1:
            problems.append(f"risk {number}: duplicate summary row")
    return problems


def check_body(body: str) -> list[str]:
    """Return every way ``body`` departs from the team template."""
    body = mask_fences(strip_comments(body))
    problems = [
        f"add a '## {name}' section" for name in SECTIONS if not section(body, name)
    ]
    issue = section(body, "Issue")
    if issue and not has_closing_link(issue):
        problems.append(
            "Issue: link the issue with a closing keyword, e.g. 'Closes #7'"
        )
    danger = section(body, "Merge Danger") or ""
    if not re.search(r"\*\*Door:\*\*\s*(one|two)-way", danger, re.IGNORECASE):
        problems.append(
            "Merge Danger: state '**Door:** one-way' or '**Door:** two-way'"
        )
    if not re.search(r"\*\*Blast Radius:\*\*[ \t]*\S", danger):
        problems.append("Merge Danger: describe the '**Blast Radius:**'")
    risks = section(body, "Risk Assessment") or ""
    rows, row_problems = parse_rows(risks)
    problems += row_problems
    if not rows and not row_problems:
        problems.append(
            "Risk Assessment: add a risk summary table with one row per risk"
        )
    problems += check_risk_sections(risks, rows)
    for row in rows:
        problems += check_row(row)
    maximum = MAXIMUM.search(risks)
    if not maximum:
        problems.append(
            "Risk Assessment: state the maximum revalidation/reverification"
        )
    else:
        levels = [r.revalidation.split(":")[0].strip() for r in rows]
        known = [lvl for lvl in levels if lvl in REVALIDATION_LEVELS]
        highest = max(known, key=REVALIDATION_LEVELS.index, default=None)
        stated = maximum.group(1).split(":")[0].strip()
        if stated not in REVALIDATION_LEVELS:
            problems.append(
                "Risk Assessment: the maximum revalidation must be one of "
                + ", ".join(REVALIDATION_LEVELS)
            )
        elif highest and stated != highest:
            problems.append(
                f"Risk Assessment: the maximum revalidation is {highest}, not {stated}"
            )
    return problems


def main() -> None:
    """Check a pull request body from a file or standard input."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("body", nargs="?", type=Path, help="file holding the PR body")
    args = parser.parse_args()
    body = args.body.read_text(encoding="utf-8") if args.body else sys.stdin.read()
    problems = check_body(body)
    for problem in problems:
        print(annotation("error", "PR body", problem))
    if problems:
        print("See .github/pull_request_template.md for the expected layout.")
        sys.exit(1)
    print("PR body follows the team template.")


if __name__ == "__main__":
    main()
