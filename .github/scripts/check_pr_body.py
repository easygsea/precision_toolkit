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
from collections.abc import Iterator
from pathlib import Path

from check_summary import annotation

SECTIONS = ("Issue", "Summary", "Merge Danger", "Risk Assessment")
REVALIDATION_LEVELS = (
    "None", "Informal Functional Testing", "Formal Functional Testing",
    "CMS validation", "Full validation",
)  # fmt: skip
LEVELS = ", ".join(REVALIDATION_LEVELS)
RISK_LEVELS = ((20, "High Risk"), (8, "Medium Risk"), (2, "Low Risk"))
AXIS_RANGE = range(1, 5)
COLUMNS = ("severity", "probability", "detectability", "risk level", "revalidation")
# Blockquote, list and task markers that may start a line.
MARKERS = (
    r"^(?: {0,3}>[ \t]?"
    r"|[ \t]*(?:[-*+]|[0-9]{1,9}[.)])(?:[ \t]+\[[ xX]\])?(?:[ \t]+|$))*"
)
FENCE = re.compile(MARKERS + r" {0,3}(`{3,}|~{3,})")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
SCORE_CELL = re.compile(r"^(\d+)\s*\(([^)]+)\)$")
CLOSING_LINK = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+"
    r"(?:(?:[\w-]+/[\w.-]+)?#|https://github\.com/[\w.-]+/[\w.-]+/issues/)\d+\b",
    re.IGNORECASE,
)
MAXIMUM = re.compile(r"\*\*Maximum revalidation/reverification required:\*\* *(\S.*)")
RISK_HEADING = re.compile(
    r"^ {0,3}#{3,6}[ \t]+[*_]*Risk[*_]*[ \t]+[*_]*#?[ \t]*[*_]*(\d+)[*_]*\b",
    re.MULTILINE | re.IGNORECASE,
)


def mask_code(body: str) -> str:
    """Drop HTML comments and replace fenced code with a placeholder line."""
    lines, fence = [], ""
    for line in re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL).splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence):
                fence = ""
            elif re.sub(MARKERS, "", line).strip():
                lines.append("[code block]")
        elif match:
            fence = match[1]
        else:
            lines.append(line)
    return "\n".join(lines)


def has_closing_link(issue: str) -> bool:
    """Look for a closing keyword outside indented code and inline code spans."""
    issue = re.sub(r"(?m)^(?: {0,3}>[ \t]?)*(?: {4}| {0,3}\t).*", "", issue)
    prose = re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", "", issue, flags=re.DOTALL)
    return bool(CLOSING_LINK.search(prose))


def section(body: str, name: str) -> str | None:
    """Return the text under the ``## name`` heading, or None when absent."""
    pattern = rf"^##[ \t]+{re.escape(name)}[ \t]*$(.*?)(?=^##\s|\Z)"
    match = re.search(pattern, body, re.MULTILINE | re.DOTALL)
    return match.group(1).rstrip() if match else None


def risk_level(score: int) -> str:
    """Return the named level for a risk score."""
    return next(name for floor, name in RISK_LEVELS if score >= floor)


def table_cells(line: str) -> list[str]:
    """Split on unescaped pipes, allowing optional outer delimiters."""
    line = line.strip().removeprefix("|")
    cells, start = [], 0
    # Consume escape pairs first so only an odd backslash count escapes a pipe.
    for match in re.finditer(r"\\.|\|", line):
        if match[0] == "|":
            cells.append(line[start : match.start()].strip())
            start = match.end()
    if start < len(line):
        cells.append(line[start:].strip())
    return cells


def summary_tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    """Return each table whose first header cell is ``Risk #``, with its rows."""
    found: list[tuple[list[str], list[list[str]]]] = []
    lines = text.splitlines()
    for k, line in enumerate(lines[:-1]):
        header, separator = table_cells(line), table_cells(lines[k + 1])
        is_table = "|" in line and not re.match(r"^(?: {4}| {0,3}\t)", line)
        if not is_table or not all(SEPARATOR_CELL.match(c) for c in separator):
            continue
        if len(separator) != len(header) or not re.match(
            r"^Risk\s*#", header[0].strip("*_"), re.IGNORECASE
        ):
            continue
        rows = []
        for row in lines[k + 2 :]:
            if "|" not in row or re.match(r"^(?: {4}| {0,3}\t)", row):
                break
            rows.append(table_cells(row))
        found.append(([cell.strip("*_").casefold() for cell in header], rows))
    return found


def check_rows(risks: str) -> tuple[list[int], list[str], list[str]]:
    """Return the summary rows' risk numbers and revalidations, and any problems."""
    numbers, revalidations, problems = [], [], []
    for header, body in summary_tables(risks):
        columns = tuple(cell.partition(" (")[0] for cell in header[1:])
        if len(columns) != len(COLUMNS) or any(
            not column.startswith(name)
            for column, name in zip(columns, COLUMNS, strict=True)
        ):
            problems.append(
                "Risk summary columns must be Risk #, Severity, Probability, "
                "Detectability, Risk Level, Revalidation in that order"
            )
            continue
        for cells in body:
            score = SCORE_CELL.match(cells[4]) if len(cells) == len(header) else None
            if not score or not all(c.isdigit() for c in cells[:4]):
                problems.append(f"risk row is not filled in: | {' | '.join(cells)} |")
                continue
            number, *axes = map(int, cells[:4])
            numbers.append(number)
            problems += check_row(number, axes, int(score[1]), score[2], cells[5])
            revalidations.append(cells[5].partition(":")[0].strip())
    return numbers, revalidations, problems


def check_row(
    number: int, axes: list[int], score: int, level: str, revalidation: str
) -> Iterator[str]:
    """Yield the problems with one risk summary row."""
    valid = all(axis in AXIS_RANGE for axis in axes)
    expected = axes[0] * (axes[1] + axes[2])
    name, _, scope = (part.strip() for part in revalidation.partition(":"))
    if not valid:
        yield f"risk {number}: score each axis from 1 to 4"
    if score != expected:
        yield (
            f"risk {number}: score is {score}, but Severity * "
            f"(Probability + Detectability) = {expected}"
        )
    if valid and level.strip().casefold() != risk_level(expected).casefold():
        yield f"risk {number}: a score of {expected} is {risk_level(expected)}"
    if name not in REVALIDATION_LEVELS:
        yield f"risk {number}: revalidation must start with one of {LEVELS}"
    elif name != "None" and not scope:
        yield f"risk {number}: add a revalidation scope after '{name}:'"


def check_risk_sections(text: str, numbers: list[int]) -> Iterator[str]:
    """Require one described ``### Risk N`` heading for each summary row."""
    headings: Counter[int] = Counter()
    described = set()
    text = RISK_HEADING.sub(r"### Risk \1", text)
    for block in re.split(r"^###[ \t]+", text, flags=re.MULTILINE)[1:]:
        title, _, detail = block.partition("\n")
        if match := re.match(r"Risk\s+(\d+)\b", title, re.IGNORECASE):
            headings[int(match[1])] += 1
            if has_description(detail):
                described.add(int(match[1]))
    counts = Counter(numbers)
    for number in sorted(headings.keys() | counts.keys()):
        if headings[number] > 1:
            yield f"risk {number}: duplicate heading"
        if number not in described:
            yield f"risk {number}: add a description under '### Risk {number}:'"
        if not counts[number]:
            yield f"risk {number}: missing summary row"
        elif counts[number] > 1:
            yield f"risk {number}: duplicate summary row"


def has_description(detail: str) -> bool:
    """Return whether prose, a code block or a populated table describes a risk.

    Markdown markers, headings and the maximum revalidation line do not.
    """
    for line in detail.splitlines():
        line = re.sub(MARKERS, "", line).strip()
        cells = table_cells(line) if "|" in line else []
        separator = cells and all(SEPARATOR_CELL.match(c) for c in cells)
        prose = re.search(r"[^\W_]", line) and not line.startswith(("#", "**Max"))
        if prose and not separator:
            return True
    return False


def check_body(body: str) -> Iterator[str]:
    """Yield every way ``body`` departs from the team template."""
    body = mask_code(body)
    for name in SECTIONS:
        if not section(body, name):
            yield f"add a '## {name}' section"
    issue = section(body, "Issue")
    if issue and not has_closing_link(issue):
        yield "Issue: link the issue with a closing keyword, e.g. 'Closes #7'"
    danger = section(body, "Merge Danger") or ""
    if not re.search(r"\*\*Door:\*\*\s*(one|two)-way", danger, re.IGNORECASE):
        yield "Merge Danger: state '**Door:** one-way' or '**Door:** two-way'"
    if not re.search(r"\*\*Blast Radius:\*\*[ \t]*\S", danger):
        yield "Merge Danger: describe the '**Blast Radius:**'"
    risks = section(body, "Risk Assessment") or ""
    numbers, revalidations, row_problems = check_rows(risks)
    if not numbers and not row_problems:
        yield "Risk Assessment: add a risk summary table with one row per risk"
    yield from row_problems
    yield from check_risk_sections(risks, numbers)
    maximum = MAXIMUM.search(risks)
    known = [level for level in revalidations if level in REVALIDATION_LEVELS]
    highest = max(known, key=REVALIDATION_LEVELS.index, default=None)
    stated = maximum[1].split(":")[0].strip() if maximum else None
    if stated is None:
        yield "Risk Assessment: state the maximum revalidation/reverification"
    elif stated not in REVALIDATION_LEVELS:
        yield f"Risk Assessment: the maximum revalidation must be one of {LEVELS}"
    elif highest and stated != highest:
        yield f"Risk Assessment: the maximum revalidation is {highest}, not {stated}"


def main() -> None:
    """Check a pull request body from a file or standard input."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("body", nargs="?", type=Path, help="file holding the PR body")
    args = parser.parse_args()
    body = args.body.read_text(encoding="utf-8") if args.body else sys.stdin.read()
    problems = list(check_body(body))
    for problem in problems:
        print(annotation("error", "PR body", problem))
    if problems:
        print("See .github/pull_request_template.md for the expected layout.")
        sys.exit(1)
    print("PR body follows the team template.")


if __name__ == "__main__":
    main()
