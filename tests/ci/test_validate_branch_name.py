"""Tests for the branch name validator run by pre-commit and Bamboo."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BRANCH_VALIDATOR = REPO_ROOT / ".pre-commit/validate_branch_name.sh"

BRANCH_CASES = {
    "main": True,
    "feature/123.example": True,
    "bugfix/123.fix_parser": True,
    "improvement/45.speed-up": True,
    "release/v1.2.3.123": True,
    "hotfix/v1.2.3.123.example": True,
    "copilot/fix-123": True,
    "copilot/add-parser.v2": True,
    "feature/OTHER-123.example": False,
    "feature/CDI-123.example": False,
    "bugfix/CDI-123.fix_parser": False,
    "release/v1.2.3.CDI-123": False,
    "hotfix/v1.2.3.CDI-123.example": False,
    "feature/123": False,
    "feature/123.bad.description": False,
    "release/v1.2.123": False,
    "copilot/": False,
    "copilot/bad name": False,
    "other-bot/fix-123": False,
}


def validate_branch(branch: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the branch validator on ``branch`` with optional arguments."""
    return subprocess.run(
        ["bash", str(BRANCH_VALIDATOR), *args],
        env={**os.environ, "BRANCH_NAME": branch},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(("branch", "allowed"), BRANCH_CASES.items())
def test_branch_validator(branch: str, allowed: bool) -> None:
    """Accept only names that follow the naming contract or Copilot's pattern."""
    result = validate_branch(branch)
    assert (result.returncode == 0) is allowed, result.stderr


def test_branch_validator_rejects_arguments() -> None:
    """An unexpected argument is a usage error rather than a silent pass."""
    assert validate_branch("feature/1.x", "--strict").returncode == 2


def test_workflow_passes_branch_to_check() -> None:
    """Validate the PR source branch even when checkout leaves HEAD detached."""
    workflow = REPO_ROOT / ".github/workflows/check.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["lint-and-python-tests"][
        "steps"
    ]
    check = next(step for step in steps if "src/check.sh" in step.get("run", ""))
    assert (
        check.get("env", {}).get("BRANCH_NAME")
        == "${{ github.head_ref || (github.ref_type == 'tag' && 'HEAD') "
        "|| github.ref_name }}"
    )
