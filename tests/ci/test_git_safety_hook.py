"""Tests for the Copilot and Claude Code hook that blocks destructive Git commands."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".github/hooks/scripts/block-dangerous-git.sh"
CLAUDE_SETTINGS = REPO_ROOT / ".claude/settings.json"

pytestmark = pytest.mark.skipif(
    shutil.which("jq") is None, reason="jq is required by the Git safety hook"
)

BLOCKED = [
    "git push",
    "git  push",
    "git push --force origin main",
    "git -C . push origin feature",
    "git -c core.hooksPath=/dev/null push",
    "sudo /usr/bin/git push",
    "ls && git push",
    "echo $(git push)",
    'bash -c "git push"',
    "git reset --hard",
    "git reset HEAD~1 --hard",
    "git clean -f",
    "git clean -fd",
    "git clean -xfd",
    "git clean -df",
    "git clean --force",
    "git branch -D old",
    "git branch -Df old",
    "git branch --delete --force old",
    "git branch -d -f old",
    "git checkout .",
    "git checkout -- .",
    "git checkout -f main",
    "git restore .",
    "git restore --worktree --staged .",
    "git commit --no-verify -m 'message'",
    "git commit -nm message",
    "git commit -n -m message",
    "git merge --no-verify feature",
    "git stash clear",
    "git stash drop",
    "git push 'unbalanced",
]

ALLOWED = [
    "git status --short",
    "git log --oneline -5",
    "git diff -- .",
    "git add .",
    "git clean -d",
    "git reset --soft HEAD~1",
    "git branch -d merged",
    "git branch -f topic HEAD",
    "git checkout main",
    "git checkout .github/hooks/README.md",
    "git restore --staged .",
    "git restore src/check.sh",
    "git commit -m 'fix -n handling'",
    "git commit -am 'update docs'",
    "git commit -m 'it'\\''s fine'",
    "git stash pop",
    "git",
    "uv run pytest -q",
    "rg -n 'git push' docs",
]


def run_hook(payload: str) -> subprocess.CompletedProcess[str]:
    """Run the hook with ``payload`` on standard input."""
    return subprocess.run(
        ["bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )


def claude_payload(command: str) -> str:
    """Build a VS Code or Claude Code style ``tool_input`` payload."""
    return json.dumps({"tool_input": {"command": command}})


def copilot_payload(command: str) -> str:
    """Build a Copilot CLI style ``toolArgs`` payload."""
    return json.dumps(
        {"toolName": "bash", "toolArgs": json.dumps({"command": command})}
    )


@pytest.mark.parametrize("command", BLOCKED)
def test_blocks_destructive_commands(command: str) -> None:
    """Deny destructive Git commands however they are spelled or wrapped."""
    result = run_hook(claude_payload(command))

    assert result.returncode == 2, result.stderr
    assert result.stderr.startswith("BLOCKED:")


@pytest.mark.parametrize("command", ALLOWED)
def test_allows_safe_commands(command: str) -> None:
    """Let inspection and non-destructive Git commands through."""
    result = run_hook(claude_payload(command))

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("command", "status"), [("git push", 2), ("git status --short", 0)]
)
def test_reads_copilot_cli_payloads(command: str, status: int) -> None:
    """Apply the same policy to Copilot CLI ``toolArgs`` payloads."""
    assert run_hook(copilot_payload(command)).returncode == status


@pytest.mark.parametrize("payload", ["", "not json", '{"toolName": "bash"}'])
def test_denies_malformed_payloads(payload: str) -> None:
    """Fail closed when the command cannot be read."""
    result = run_hook(payload)

    assert result.returncode == 2
    assert "invalid shell-command payload" in result.stderr


def test_claude_code_settings_run_the_hook() -> None:
    """Register the same script as a Claude Code ``PreToolUse`` hook on Bash."""
    settings = json.loads(CLAUDE_SETTINGS.read_text(encoding="utf-8"))
    commands = [
        hook["command"]
        for entry in settings["hooks"]["PreToolUse"]
        if entry["matcher"] == "Bash"
        for hook in entry["hooks"]
    ]
    assert any(HOOK.name in command for command in commands), commands
