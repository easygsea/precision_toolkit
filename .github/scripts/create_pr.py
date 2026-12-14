"""Render a PR from stdin JSON or validate an existing Markdown file."""

import json
import re
import sys
from pathlib import Path

from check_pr_body import AXIS_RANGE, REVALIDATION_LEVELS, RISK_LEVELS, check_body

TEMPLATE = Path(__file__).resolve().parents[1] / "pull_request_template.md"


def render(
    issue: str,
    summary: str,
    door: str,
    impact: str,
    risks: list[tuple[str, int, int, int, str]],
) -> str:
    """Fill the repository template using the checker's scoring rules."""
    if not isinstance(impact, str) or not impact.strip():
        raise ValueError("Describe the blast radius")
    descriptions, rows = [], []
    highest = 0
    for number, (detail, severity, probability, detection, validation) in enumerate(
        risks, 1
    ):
        axes = severity, probability, detection
        if not all(type(axis) is int and axis in AXIS_RANGE for axis in axes):
            raise ValueError(f"Risk {number}: expected integer scores 1–4")
        score = severity * (probability + detection)
        level = next(name for floor, name in RISK_LEVELS if score >= floor)
        index = REVALIDATION_LEVELS.index(validation.partition(":")[0].strip())
        highest = max(highest, index)
        descriptions.append(f"### Risk {number}:\n\n{detail.strip()}")
        scope = validation.replace("|", r"\|")
        rows.append(
            f"| {number} | {severity} | {probability} | {detection} | "
            f"{score} ({level}) | {scope} |"
        )

    template = re.sub(r"<!--.*?-->\s*", "", TEMPLATE.read_text(), flags=re.DOTALL)
    fields = {
        "Closes " + "#": f"Closes {issue}",
        "## Summary": "## Summary\n\n" + summary.strip(),
        "**Door:** two-way": f"**Door:** {door}",
        "**Blast Radius:**": f"**Blast Radius:** {impact}",
        "### Risk 1:": "\n\n".join(descriptions),
        "**Maximum revalidation/reverification required:**": (
            "**Maximum revalidation/reverification required:** "
            + REVALIDATION_LEVELS[highest]
        ),
    }
    lines = template.splitlines()
    for key in fields:
        if key not in lines:
            raise ValueError(f"Template missing {key}")
    return "\n".join(
        "\n".join(rows) if line.startswith("| 1 ") else fields.get(line, line)
        for line in lines
    )


def main() -> None:
    """Only write a draft after validation succeeds."""
    if sys.argv[2:]:
        sys.exit("Usage: create_pr.py [BODY.md]")
    try:
        body = (
            Path(sys.argv[1]).read_text()
            if sys.argv[1:]
            else render(*json.load(sys.stdin))
        )
    except (ValueError, TypeError, AttributeError, OSError) as error:
        sys.exit(str(error))
    if problems := list(check_body(body)):
        sys.exit("\n".join(problems))
    if not sys.argv[1:]:
        print(body)


if __name__ == "__main__":
    main()
