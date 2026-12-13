"""Summarize Check workflow results for reviewers and agents.

Writes a short Markdown summary for ``$GITHUB_STEP_SUMMARY`` and prints GitHub
workflow annotations, which ``gh run view <run-id>`` lists without downloading logs.

Usage:
    python .github/scripts/check_summary.py junit REPORT.xml --summary PATH
    python .github/scripts/check_summary.py check-log CHECK.log --summary PATH
    python .github/scripts/check_summary.py stats REPORT.xml
    python .github/scripts/check_summary.py png-only REPORT.xml
    python .github/scripts/check_summary.py skipped REPORT.xml

``skipped`` prints the skip count. Stats adds png-only or other for check.sh.
``png-only`` exits 0 when a pytest JUnit report failed only on PNG checksum
mismatches, which are expected outside the release container, and 1 otherwise.
A missing report exits 1.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_ANNOTATIONS = 10
MAX_LISTED = 50
MAX_MESSAGE_CHARS = 300
STEP_LINE = re.compile(r"^(PASS|FAIL|WARN|SKIP) (.+)$")
KEPT_LINE = re.compile(r"^(?:(PASS|FAIL|WARN|SKIP) .+|FAILED \S+.*|Summary: .*)$")
CHECKSUM_MISMATCH = re.compile(r"^AssertionError: checksum mismatch: (.+)$")


def escape_data(value: str) -> str:
    """Escape an annotation message for a GitHub workflow command."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotation(level: str, title: str, message: str) -> str:
    """Format one GitHub workflow annotation command."""
    title = escape_data(title).replace(":", "%3A").replace(",", "%2C")
    return f"::{level} title={title}::{escape_data(message)}"


def parse_junit(path: Path) -> tuple[int, list[tuple[str, str]], int]:
    """Return a JUnit report's test count, ``(name, message)`` failures and skips."""
    cases = list(ET.parse(path).getroot().iter("testcase"))
    failures, skipped = [], 0
    for case in cases:
        problem = case.find("failure")
        problem = case.find("error") if problem is None else problem
        if problem is None:
            skipped += case.find("skipped") is not None
            continue
        classname, name = case.get("classname", ""), case.get("name", "")
        detail = problem.get("message") or problem.text or problem.tag
        lines = [line.strip() for line in detail.splitlines() if line.strip()]
        message = lines[0][:MAX_MESSAGE_CHARS] if lines else ""
        failures.append((f"{classname}::{name}" if classname else name, message))
    return len(cases), failures, skipped


def only_png_checksum_failures(root: ET.Element) -> bool:
    """Only PNG mismatches can be downgraded, never errors or empty reports."""
    failures = list(root.iter("failure"))
    if root.find(".//error") is not None or not failures:
        return False
    for failure in failures:
        first = (failure.get("message") or "\n").splitlines()[0]
        match = CHECKSUM_MISMATCH.match(first)
        files = match.group(1).split(", ") if match else []
        if not files or not all(name.endswith(".png") for name in files):
            return False
    return True


def junit_report(path: Path, title: str) -> tuple[str, list[str]]:
    """Build the Markdown summary and annotations for a JUnit report."""
    tests, failures, skipped = parse_junit(path)
    passed = tests - len(failures) - skipped
    lines = [
        f"## {title}",
        "",
        f"{tests} tests: {passed} passed, {len(failures)} failed, {skipped} skipped.",
    ]
    if failures:
        lines += ["", "| Failed test | Message |", "| --- | --- |"]
        for name, message in failures[:MAX_LISTED]:
            cell = message.replace("|", "\\|")
            lines.append(f"| `{name}` | {cell} |")
        if len(failures) > MAX_LISTED:
            hidden = len(failures) - MAX_LISTED
            lines.append(f"\n{hidden} more failures are in the JUnit artifact.")
    annotations = [
        annotation("error", name, message or "failed")
        for name, message in failures[:MAX_ANNOTATIONS]
    ]
    return "\n".join(lines) + "\n", annotations


def check_log_report(path: Path, title: str) -> tuple[str, list[str]]:
    """Build the Markdown summary and annotations for ``src/check.sh`` output."""
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    kept = [line for line in text if KEPT_LINE.match(line)]
    annotations = [
        annotation("error" if m[1] == "FAIL" else "warning", f"check.sh {m[1]}", m[0])
        for m in map(STEP_LINE.match, text)
        if m and m[1] != "PASS"
    ]
    body = "\n".join(kept[:MAX_LISTED])
    return f"## {title}\n\n```text\n{body}\n```\n", annotations[:MAX_ANNOTATIONS]


def main() -> None:
    """Write the summary and print annotations."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "kind", choices=["junit", "check-log", "stats", "png-only", "skipped"]
    )
    parser.add_argument("report", type=Path)
    parser.add_argument("--summary", type=Path, help="Markdown file to append to")
    parser.add_argument("--title", help="Summary heading")
    args = parser.parse_args()
    if args.kind in {"stats", "skipped", "png-only"}:
        try:
            root = ET.parse(args.report).getroot()
        except (OSError, ET.ParseError) as error:
            sys.exit(f"Could not read the JUnit report: {error}")
        if args.kind == "png-only":
            sys.exit(0 if only_png_checksum_failures(root) else 1)
        skipped = sum(
            case.find("skipped") is not None for case in root.iter("testcase")
        )
        if args.kind == "stats":
            print(skipped, "png-only" if only_png_checksum_failures(root) else "other")
        else:
            print(skipped)
        return
    junit = args.kind == "junit"
    title = args.title or ("Workflow tests" if junit else "check.sh")
    if not args.report.is_file():
        what = "JUnit report" if junit else "check.sh log"
        message = f"No {what} was produced; read the failed step log."
        summary = f"## {title}\n\n{message}\n"
        annotations = [annotation("error", title, message)]
    elif junit:
        summary, annotations = junit_report(args.report, title)
    else:
        summary, annotations = check_log_report(args.report, title)
    if args.summary is not None:
        with args.summary.open("a", encoding="utf-8") as handle:
            handle.write(summary)
    else:
        print(summary)
    for line in annotations:
        print(line)
    if not args.report.is_file():
        sys.exit(1)


if __name__ == "__main__":
    main()
