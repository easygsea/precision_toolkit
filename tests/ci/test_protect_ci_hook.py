"""Tests for the Copilot hook that keeps agents from editing CI files."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".github/hooks/scripts/protect-ci.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("jq") is None, reason="jq is required by the CI protection hook"
)

PROTECTED = [
    ".github/workflows/check.yml",
    ".github/hooks/scripts/protect-ci.sh",
    ".github/actions/setup-nextflow/action.yml",
    ".github/scripts/check_pr_body.py",
    ".github/CODEOWNERS",
    "src/check.sh",
    "src/test_image.sh",
    "src/run_workflow_tests.sh",
]

UNPROTECTED = ["src/precision_toolkit/__init__.py", "docs/README.md", "README.md"]


def run_hook(
    payload: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the hook with ``payload`` on stdin."""
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def edit_payload(path: str) -> str:
    """Build a Copilot CLI style edit payload."""
    return json.dumps({"toolName": "edit", "toolArgs": json.dumps({"path": path})})


def bash_payload(command: str) -> str:
    """Build a ``PreToolUse`` alias style shell payload."""
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def assert_denied(result: subprocess.CompletedProcess[str]) -> None:
    """Check the Copilot denial contract: JSON on stdout and exit status 0."""
    assert result.returncode == 0, result
    decision = json.loads(result.stdout)
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"].startswith("BLOCKED:")


def assert_allowed(result: subprocess.CompletedProcess[str]) -> None:
    """Check that Copilot continues with no decision and no hook error."""
    assert result.returncode == 0, result
    assert result.stdout == ""


@pytest.mark.parametrize("path", PROTECTED)
def test_edits_to_protected_paths_are_denied(path: str) -> None:
    """Deny file edits to every executable CI path."""
    assert_denied(run_hook(edit_payload(path)))


@pytest.mark.parametrize("path", PROTECTED)
def test_shell_writes_to_protected_paths_are_denied(path: str) -> None:
    """Deny shell commands that write to a protected path."""
    assert_denied(run_hook(bash_payload(f"echo x > {path}")))


@pytest.mark.parametrize("path", UNPROTECTED)
def test_edits_elsewhere_are_allowed(path: str) -> None:
    """Let edits outside the protected paths through."""
    assert_allowed(run_hook(edit_payload(path)))


def test_reading_protected_paths_is_allowed() -> None:
    """Let shell commands that only read protected paths through."""
    assert_allowed(run_hook(bash_payload("cat src/check.sh")))


@pytest.mark.parametrize("payload", ["", "not json", '{"toolName": "edit"}'])
def test_malformed_payloads_are_denied(payload: str) -> None:
    """Fail closed with a JSON denial when the request cannot be read."""
    assert_denied(run_hook(payload))


def test_denies_without_jq(tmp_path: Path) -> None:
    """Emit a valid JSON denial even when ``jq`` is not on ``PATH``."""
    (tmp_path / "cat").symlink_to(shutil.which("cat") or "/bin/cat")
    assert_denied(run_hook(edit_payload("README.md"), env={"PATH": str(tmp_path)}))


def codeowned_paths() -> list[str]:
    """Return a file path under each CODEOWNERS entry."""
    lines = (REPO_ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines()
    entries = [line.split()[0].lstrip("/") for line in lines if line.strip()]
    return [f"{e}file" if e.endswith("/") else e for e in entries]


@pytest.mark.parametrize("path", codeowned_paths())
def test_every_code_owned_path_is_protected(path: str) -> None:
    """Keep the hook's protected paths in step with CODEOWNERS."""
    assert_denied(run_hook(edit_payload(path)))
