"""Tests that agent-facing instructions only reference files that exist."""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "src" / "precision_toolkit"
AGENT_DOCS = sorted(
    path
    for pattern in (
        "AGENTS.md",
        ".github/agents/*.md",
        ".github/skills/**/*.md",
    )
    for path in REPO_ROOT.glob(pattern)
)
CODE_SPAN = re.compile(r"`([^`\s<>]+)`")
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
AGENTS_MD_BUDGET_BYTES = 1024
PATH_LIKE = re.compile(
    r"^[\w.*-]+(/[\w.*-]*)+$|^[\w-]+\.(md|py|sh|nf|toml|yaml|yml|json)$"
)


def _referenced_paths(doc: Path) -> set[str]:
    """Return the path-like code spans and relative link targets in ``doc``."""
    text = doc.read_text(encoding="utf-8")
    spans = {s for s in CODE_SPAN.findall(text) if PATH_LIKE.match(s)}
    links = {t for t in LINK.findall(text) if "://" not in t}
    return spans | links


def _exists(reference: str, doc: Path) -> bool:
    """Return whether ``reference`` resolves from the repo, package, or ``doc``.

    A bare file or directory name may live anywhere in the repository.
    """
    target = reference.rstrip("/")
    if "/" not in target:
        return any(REPO_ROOT.glob(f"**/{target}"))
    bases = (REPO_ROOT, PACKAGE_ROOT, doc.parent)
    return any(any(base.glob(target)) for base in bases)


@pytest.mark.parametrize("doc", AGENT_DOCS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_agent_doc_references_existing_paths(doc: Path) -> None:
    """Every file or directory an agent doc names exists in the repository."""
    missing = sorted(r for r in _referenced_paths(doc) if not _exists(r, doc))
    assert not missing, f"{doc.name} references missing paths: {missing}"


def test_agents_md_stays_within_budget() -> None:
    """AGENTS.md holds only what no check can enforce, so it stays small."""
    size = (REPO_ROOT / "AGENTS.md").stat().st_size
    assert size <= AGENTS_MD_BUDGET_BYTES, (
        f"AGENTS.md is {size} bytes (budget {AGENTS_MD_BUDGET_BYTES}): turn the new "
        "rule into a test, lint, or hook instead of prose"
    )
