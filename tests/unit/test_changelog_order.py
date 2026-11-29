"""Tests that the latest CHANGELOG version lists its entries in the agreed order."""

import re
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[2] / "CHANGELOG.md"
PREFIX_ORDER = (
    "Hotfix",
    "New Workflow",
    "New Standalone Utility",
    "Feature",
    "Improvement",
    "Bugfix",
)
ENTRY = re.compile(r"^- (?P<prefix>[A-Za-z ]+): (?P<text>.+)$")


def latest_version_entries() -> list[str]:
    """Return the entry lines under the first version heading of ``CHANGELOG.md``."""
    entries: list[str] = []
    in_latest = False
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            if in_latest:
                break
            in_latest = True
        elif in_latest and line.startswith("- "):
            entries.append(line)
    return entries


def sort_key(entry: str) -> tuple[int, str]:
    """Return the position of ``entry`` by prefix rank, then case-insensitive text."""
    match = ENTRY.match(entry)
    assert match, f"entry does not start with a known prefix: {entry}"
    prefix = match["prefix"]
    assert prefix in PREFIX_ORDER, f"unknown prefix {prefix!r} in: {entry}"
    return PREFIX_ORDER.index(prefix), match["text"].casefold()


def test_latest_version_has_entries() -> None:
    """Require at least one entry under the latest version heading."""
    assert latest_version_entries()


def test_latest_version_entries_are_sorted() -> None:
    """Order entries by prefix rank, then alphabetically within each prefix."""
    entries = latest_version_entries()
    expected = sorted(entries, key=sort_key)
    assert entries == expected, "Expected order:\n" + "\n".join(expected)
