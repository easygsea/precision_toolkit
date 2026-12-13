"""Summarize Check workflow results for reviewers and agents.

Writes a short Markdown summary for ``$GITHUB_STEP_SUMMARY`` and prints GitHub
workflow annotations, which ``gh run view <run-id>`` lists without downloading logs.

Usage:
    python .github/scripts/check_summary.py junit REPORT.xml --summary PATH
    python .github/scripts/check_summary.py check-log CHECK.log --summary PATH
    python .github/scripts/check_summary.py png-only REPORT.xml
    python .github/scripts/check_summary.py skipped REPORT.xml

``skipped`` prints the number of skipped test cases in the JUnit report.
``png-only`` exits 0 when a pytest JUnit report failed only on PNG checksum
mismatches, which are expected outside the release container, and 1 otherwise.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

MAX_ANNOTATIONS = 10
MAX_LISTED = 50
MAX_MESSAGE_CHARS = 300
STEP_LINE = re.compile(r"^(PASS|FAIL|WARN|SKIP) (.+)$")
FAILED_TEST_LINE = re.compile(r"^FAILED (\S+)")
SUMMARY_LINE = re.compile(r"^Summary: ")
CHECKSUM_MISMATCH = re.compile(r"^AssertionError: checksum mismatch: (.+)$")


@dataclass(frozen=True)
class Failure:
    """A failed or errored test case from a JUnit report."""

    name: str
    message: str


@dataclass(frozen=True)
class JunitResult:
    """Totals and failures parsed from a JUnit report."""

    tests: int
    failures: list[Failure]
    skipped: int


def escape_data(value: str) -> str:
    """Escape an annotation message for a GitHub workflow command."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(value: str) -> str:
    """Escape an annotation property such as ``title``."""
    return escape_data(value).replace(":", "%3A").replace(",", "%2C")


def annotation(level: str, title: str, message: str) -> str:
    """Format one GitHub workflow annotation command."""
    return f"::{level} title={escape_property(title)}::{escape_data(message)}"


def first_line(text: str) -> str:
    """Return the first non-empty line of ``text``, truncated for display."""
    for line in text.splitlines():
        if line.strip():
            return line.strip()[:MAX_MESSAGE_CHARS]
    return ""


def case_name(case: ET.Element) -> str:
    """Return a readable identifier for a JUnit test case."""
    classname = case.get("classname", "")
    name = case.get("name", "")
    return f"{classname}::{name}" if classname else name


def parse_junit(path: Path) -> JunitResult:
    """Parse a JUnit XML report into totals and failures."""
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    failures = []
    skipped = 0
    for case in cases:
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        if problem is not None:
            detail = problem.get("message") or problem.text or problem.tag
            failures.append(Failure(case_name(case), first_line(detail)))
        elif case.find("skipped") is not None:
            skipped += 1
    return JunitResult(len(cases), failures, skipped)


def mismatched_files(message: str) -> list[str]:
    """Return the files named by a checksum-mismatch assertion, or ``[]``."""
    match = CHECKSUM_MISMATCH.match(message.splitlines()[0] if message else "")
    return match.group(1).split(", ") if match else []


def only_png_checksum_failures(path: Path) -> bool:
    """Return whether every problem in a JUnit report is a PNG checksum mismatch.

    Errors, such as fixture or collection errors, and failures of any other kind
    disqualify the report, as does a report with no failures at all.
    """
    if not path.is_file():
        return False
    root = ET.parse(path).getroot()
    if any(True for _ in root.iter("error")):
        return False
    failures = list(root.iter("failure"))
    if not failures:
        return False
    for failure in failures:
        files = mismatched_files(failure.get("message") or "")
        if not files or not all(name.endswith(".png") for name in files):
            return False
    return True


def junit_report(path: Path, title: str) -> tuple[str, list[str]]:
    """Build the Markdown summary and annotations for a JUnit report."""
    if not path.is_file():
        message = "No JUnit report was produced; read the failed step log."
        return f"## {title}\n\n{message}\n", [annotation("error", title, message)]
    result = parse_junit(path)
    passed = result.tests - len(result.failures) - result.skipped
    totals = (
        f"{result.tests} tests: {passed} passed, {len(result.failures)} failed, "
        f"{result.skipped} skipped."
    )
    lines = [f"## {title}", "", totals]
    if result.failures:
        lines += ["", "| Failed test | Message |", "| --- | --- |"]
        for failure in result.failures[:MAX_LISTED]:
            cell = failure.message.replace("|", "\\|")
            lines.append(f"| `{failure.name}` | {cell} |")
        hidden = len(result.failures) - MAX_LISTED
        if hidden > 0:
            lines.append(f"\n{hidden} more failures are in the JUnit artifact.")
    annotations = [
        annotation("error", failure.name, failure.message or "failed")
        for failure in result.failures[:MAX_ANNOTATIONS]
    ]
    return "\n".join(lines) + "\n", annotations


def check_log_report(path: Path, title: str) -> tuple[str, list[str]]:
    """Build the Markdown summary and annotations for ``src/check.sh`` output."""
    if not path.is_file():
        message = "No check.sh log was produced; read the failed step log."
        return f"## {title}\n\n{message}\n", [annotation("error", title, message)]
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    kept = [
        line
        for line in text
        if STEP_LINE.match(line)
        or FAILED_TEST_LINE.match(line)
        or SUMMARY_LINE.match(line)
    ]
    annotations = []
    for line in text:
        match = STEP_LINE.match(line)
        if match is None or match.group(1) == "PASS":
            continue
        status, step = match.groups()
        level = "error" if status == "FAIL" else "warning"
        annotations.append(annotation(level, f"check.sh {status}", f"{status} {step}"))
    body = "\n".join(kept[:MAX_LISTED])
    summary = f"## {title}\n\n```text\n{body}\n```\n"
    return summary, annotations[:MAX_ANNOTATIONS]


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind", choices=["junit", "check-log", "png-only", "skipped"])
    parser.add_argument("report", type=Path)
    parser.add_argument("--summary", type=Path, help="Markdown file to append to")
    parser.add_argument("--title", help="Summary heading")
    return parser.parse_args()


def main() -> None:
    """Write the summary and print annotations."""
    args = parse_args()
    if args.kind == "skipped":
        print(parse_junit(args.report).skipped)
        return
    if args.kind == "png-only":
        sys.exit(0 if only_png_checksum_failures(args.report) else 1)
    if args.kind == "junit":
        summary, annotations = junit_report(args.report, args.title or "Workflow tests")
    else:
        summary, annotations = check_log_report(args.report, args.title or "check.sh")
    if args.summary is not None:
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(summary)
    else:
        print(summary)
    for line in annotations:
        print(line)


if __name__ == "__main__":
    main()
