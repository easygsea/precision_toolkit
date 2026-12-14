"""Check branch naming rules and the branch supplied by CI."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
VALID = [
    "main",
    "HEAD",
    "feature/v2.0.0.123.add_login_page",
    "improvement/v1.5.1.9.use_ci_built_sif",
    "hotfix/v1.2.3.123.example",
    "copilot/v1.2.3.123.add-parser",
]
INVALID = {
    "feature": [
        "123.example",
        "123",
        "OTHER-123.example",
        "CDI-123.example",
        "v2.0.123.add_login_page",
        "v1.2.3.123.bad.description",
    ],
    "improvement": [
        "45.speed-up",
        "v1.05.1.9.use_ci_built_sif",
        "v1.5.1.use_ci_built_sif",
        "v1.5.1.9",
    ],
    "hotfix": ["123.example", "v1.2.3.CDI-123.example"],
    "copilot": [
        "",
        "bad name",
        "fix-123",
        "add-parser.v2",
        "123.add-parser",
        "v1.2.3.add-parser",
    ],
    "release": ["v1.2.3.123", "v1.2.3.123.example", "v1.2.123", "v1.2.3.CDI-123"],
    "bugfix": ["123.fix_parser", "v2.0.0.123.fix_parser", "CDI-123.fix_parser"],
    "other-bot": ["fix-123"],
}


@pytest.mark.parametrize(
    ("branch", "args", "expected"),
    [(name, (), 0) for name in VALID]
    + [(f"{kind}/{name}", (), 1) for kind, names in INVALID.items() for name in names]
    + [("main", ("--strict",), 2)],
)
def test_branch_validator(branch: str, args: tuple[str, ...], expected: int) -> None:
    """Check exit codes for valid names, invalid names and unexpected arguments."""
    result = subprocess.run(
        ["bash", ROOT / ".pre-commit/validate_branch_name.sh", *args],
        env={**os.environ, "BRANCH_NAME": branch},
        check=False,
    )
    assert result.returncode == expected


def test_workflow_passes_branch_to_check() -> None:
    """Validate the PR source branch even when checkout leaves HEAD detached."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/check.yml").read_text())
    steps = workflow["jobs"]["lint-and-python-tests"]["steps"]
    check = next(step for step in steps if "src/check.sh" in step.get("run", ""))
    assert check["env"]["BRANCH_NAME"] == (
        "${{ github.head_ref || (github.ref_type == 'tag' && 'HEAD') "
        "|| github.ref_name }}"
    )
