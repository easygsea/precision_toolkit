"""Tests for the commit-msg hook that keeps '#<issue>' commit subjects."""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".pre-commit/check_comment_char.sh"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def git(repo: Path, *args: str) -> None:
    """Run git in ``repo``."""
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return an empty repository that reads no global or system configuration."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(tmp_path, "init", "-q")
    return tmp_path


def run_check(repo: Path) -> subprocess.CompletedProcess[str]:
    """Run the hook in ``repo``."""
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(SCRIPT)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("config", "passes"),
    [
        ([], False),
        ([("core.commentChar", "#")], False),
        ([("core.commentChar", "auto")], False),
        ([("core.commentChar", ";"), ("core.commentString", "#")], False),
        ([("core.commentChar", ";")], True),
        ([("core.commentString", "//")], True),
        ([("commit.cleanup", "scissors")], True),
    ],
)
def test_comment_character(
    repo: Path, config: list[tuple[str, str]], passes: bool
) -> None:
    """Fail, with the fix, while Git would read a '#<issue>' subject as a comment."""
    for key, value in config:
        git(repo, "config", key, value)
    result = run_check(repo)
    assert (result.returncode == 0) is passes
    assert passes or "git config core.commentChar ';'" in result.stderr


def test_hook_runs_at_the_commit_msg_stage() -> None:
    """Register the check with pre-commit for commit messages."""
    config = (REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    entry = config.split("id: comment-char", 1)[1].split("- id:", 1)[0]
    assert "entry: .pre-commit/check_comment_char.sh" in entry
    assert "stages: [commit-msg]" in entry
