"""Tests that every published release version reference agrees."""

import re
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGE = "oras://ghcr.io/easygsea/precision_toolkit"


def _single_match(pattern: str, path: Path) -> str:
    """Return the only capture of ``pattern`` in ``path``, failing otherwise."""
    matches = re.findall(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    assert len(matches) == 1, f"expected one match of {pattern!r} in {path.name}"
    return matches[0]


def _pyproject_version() -> str:
    """Return the package version declared in ``pyproject.toml``."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def _container_tag() -> str:
    """Return the container tag pinned in ``nextflow.config``."""
    pattern = rf'^\s*container\s*=\s*"{re.escape(IMAGE)}:(\S+)"'
    return _single_match(pattern, REPO_ROOT / "nextflow.config")


def _readme_pull_tag() -> str:
    """Return the tag in the README versioned ``apptainer pull`` example."""
    pattern = rf"apptainer pull precision_toolkit\.sif {re.escape(IMAGE)}:(\S+)"
    return _single_match(pattern, REPO_ROOT / "README.md")


def _latest_changelog_version() -> str:
    """Return the first version heading in ``CHANGELOG.md``."""
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^### (\S+)", text, re.MULTILINE)
    assert match is not None, "CHANGELOG.md has no version heading"
    return match.group(1)


def test_pyproject_version_is_plain_semver() -> None:
    """The package version carries no ``v`` prefix."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", _pyproject_version())
    clone = _single_match(r"git clone --branch (\S+)", REPO_ROOT / "README.md")
    assert clone == f"v{_pyproject_version()}"


@pytest.mark.parametrize(
    ("location", "read_tag"),
    [
        ("nextflow.config container", _container_tag),
        ("README apptainer pull", _readme_pull_tag),
        ("CHANGELOG.md latest heading", _latest_changelog_version),
    ],
)
def test_release_tag_matches_pyproject_version(
    location: str, read_tag: Callable[[], str]
) -> None:
    """Each published tag is ``v`` followed by the ``pyproject.toml`` version."""
    assert read_tag() == f"v{_pyproject_version()}", location
