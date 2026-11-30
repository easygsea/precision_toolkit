"""Tests for the safeguards in the Bitbucket handoff GitHub Actions workflow."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github/workflows/bitbucket-handoff.yml"
REVIEW_FILTER = REPO_ROOT / ".github/scripts/handoff-reviews.jq"
CHECKS_FILTER = REPO_ROOT / ".github/scripts/handoff-checks.jq"
BRANCH_VALIDATOR = REPO_ROOT / ".pre-commit/validate_branch_name.sh"
REVIEWED_SHA = "a" * 40
OTHER_SHA = "b" * 40
CREATE_ONLY_LEASE = '--force-with-lease="$remote_ref:"'

requires_jq = pytest.mark.skipif(
    shutil.which("jq") is None, reason="jq is required for handoff filter tests"
)


def review(
    user: str,
    state: str,
    sha: str,
    submitted_at: str,
    user_type: str = "User",
    association: str = "MEMBER",
) -> dict[str, Any]:
    """Build a GitHub pull request review fixture."""
    return {
        "user": {"login": user, "type": user_type},
        "author_association": association,
        "state": state,
        "commit_id": sha,
        "submitted_at": submitted_at,
    }


def check_run(
    conclusion: str | None,
    sha: str = REVIEWED_SHA,
    app: str = "github-actions",
    status: str = "completed",
    name: str = "workflow-tests",
) -> dict[str, Any]:
    """Build a GitHub check-run fixture."""
    return {
        "name": name,
        "app": {"slug": app},
        "head_sha": sha,
        "status": status,
        "conclusion": conclusion,
    }


PRE_COMMIT_PASSED = check_run("success", name="lint-and-python-tests")


def filter_accepts(jq_filter: Path, pages: list[Any]) -> bool:
    """Return whether a jq filter accepts ``gh api --paginate --slurp`` pages."""
    result = subprocess.run(
        ["jq", "-e", "--arg", "sha", REVIEWED_SHA, "-f", str(jq_filter)],
        input=json.dumps(pages),
        capture_output=True,
        text=True,
        check=False,
    )
    assert "error" not in result.stderr, result.stderr
    return result.returncode == 0


APPROVED = review("alice", "APPROVED", REVIEWED_SHA, "2026-01-01T00:00:00Z")

REVIEW_CASES = {
    "approved": ([[APPROVED]], True),
    "no reviews": ([[]], False),
    "stale approval": (
        [[review("alice", "APPROVED", OTHER_SHA, "2026-01-01T00:00:00Z")]],
        False,
    ),
    "bot approval": (
        [[review("bot", "APPROVED", REVIEWED_SHA, "2026-01-01T00:00:00Z", "Bot")]],
        False,
    ),
    "dismissed": (
        [[review("alice", "DISMISSED", REVIEWED_SHA, "2026-01-01T00:00:00Z")]],
        False,
    ),
    "dismissed after approval": (
        [
            [
                APPROVED,
                review("alice", "DISMISSED", REVIEWED_SHA, "2026-01-02T00:00:00Z"),
            ]
        ],
        False,
    ),
    "changes requested after approval": (
        [
            [
                APPROVED,
                review(
                    "alice", "CHANGES_REQUESTED", REVIEWED_SHA, "2026-01-02T00:00:00Z"
                ),
            ]
        ],
        False,
    ),
    "approval after changes requested": (
        [
            [
                review("alice", "CHANGES_REQUESTED", OTHER_SHA, "2026-01-01T00:00:00Z"),
                review("alice", "APPROVED", REVIEWED_SHA, "2026-01-02T00:00:00Z"),
            ]
        ],
        True,
    ),
    "other reviewer requests changes": (
        [
            [
                APPROVED,
                review(
                    "bob", "CHANGES_REQUESTED", REVIEWED_SHA, "2026-01-02T00:00:00Z"
                ),
            ]
        ],
        False,
    ),
    "bot requests changes": (
        [
            [
                APPROVED,
                review(
                    "bot",
                    "CHANGES_REQUESTED",
                    REVIEWED_SHA,
                    "2026-01-02T00:00:00Z",
                    "Bot",
                ),
            ]
        ],
        True,
    ),
    "comment after approval": (
        [
            [
                APPROVED,
                review("alice", "COMMENTED", REVIEWED_SHA, "2026-01-02T00:00:00Z"),
            ]
        ],
        True,
    ),
    "collaborator approval": (
        [
            [
                review(
                    "carol",
                    "APPROVED",
                    REVIEWED_SHA,
                    "2026-01-01T00:00:00Z",
                    association="COLLABORATOR",
                )
            ]
        ],
        True,
    ),
    "outside approval": (
        [
            [
                review(
                    "mallory",
                    "APPROVED",
                    REVIEWED_SHA,
                    "2026-01-01T00:00:00Z",
                    association="NONE",
                )
            ]
        ],
        False,
    ),
    "contributor approval": (
        [
            [
                review(
                    "dave",
                    "APPROVED",
                    REVIEWED_SHA,
                    "2026-01-01T00:00:00Z",
                    association="CONTRIBUTOR",
                )
            ]
        ],
        False,
    ),
    "outside change request is ignored": (
        [
            [
                APPROVED,
                review(
                    "mallory",
                    "CHANGES_REQUESTED",
                    REVIEWED_SHA,
                    "2026-01-02T00:00:00Z",
                    association="NONE",
                ),
            ]
        ],
        True,
    ),
    "changes requested on a later page": (
        [
            [APPROVED],
            [review("bob", "CHANGES_REQUESTED", REVIEWED_SHA, "2026-01-02T00:00:00Z")],
        ],
        False,
    ),
}


@requires_jq
@pytest.mark.parametrize(
    ("pages", "allowed"), REVIEW_CASES.values(), ids=REVIEW_CASES.keys()
)
def test_review_filter(pages: list[list[dict[str, Any]]], allowed: bool) -> None:
    """Accept only a current human approval with no outstanding change requests."""
    assert filter_accepts(REVIEW_FILTER, pages) is allowed


CHECK_CASES = {
    "both passed": ([PRE_COMMIT_PASSED, check_run("success")], True),
    "missing": ([], False),
    "lint-and-python-tests missing": ([check_run("success")], False),
    "workflow-tests missing": ([PRE_COMMIT_PASSED], False),
    "lint-and-python-tests failed": (
        [
            check_run("failure", name="lint-and-python-tests"),
            check_run("success"),
        ],
        False,
    ),
    "failed": ([PRE_COMMIT_PASSED, check_run("failure")], False),
    "skipped": ([PRE_COMMIT_PASSED, check_run("skipped")], False),
    "neutral": ([PRE_COMMIT_PASSED, check_run("neutral")], False),
    "in progress": ([PRE_COMMIT_PASSED, check_run(None, status="in_progress")], False),
    "other commit": ([PRE_COMMIT_PASSED, check_run("success", sha=OTHER_SHA)], False),
    "other app": ([PRE_COMMIT_PASSED, check_run("success", app="spoofed-app")], False),
    "one of two failed": (
        [PRE_COMMIT_PASSED, check_run("success"), check_run("failure")],
        False,
    ),
    "unrelated check failed": (
        [PRE_COMMIT_PASSED, check_run("success"), check_run("failure", name="other")],
        True,
    ),
}


@requires_jq
@pytest.mark.parametrize(
    ("runs", "allowed"), CHECK_CASES.values(), ids=CHECK_CASES.keys()
)
def test_checks_filter(runs: list[dict[str, Any]], allowed: bool) -> None:
    """Require both GitHub Actions Check jobs to succeed on the reviewed SHA."""
    assert filter_accepts(CHECKS_FILTER, [{"check_runs": runs}]) is allowed


@requires_jq
def test_checks_filter_reads_every_page() -> None:
    """Reject a failure that appears only on a later page of check runs."""
    pages = [
        {"check_runs": [PRE_COMMIT_PASSED, check_run("success")]},
        {"check_runs": [check_run("failure")]},
    ]
    assert not filter_accepts(CHECKS_FILTER, pages)


BRANCH_CASES = {
    "feature/CDI-123.example": True,
    "feature/123.example": True,
    "bugfix/CDI-123.fix_parser": True,
    "improvement/45.speed-up": True,
    "release/v1.2.3.CDI-123": True,
    "hotfix/v1.2.3.CDI-123.example": True,
    "feature/OTHER-123.example": False,
    "feature/CDI-123": False,
    "feature/CDI-123.bad.description": False,
    "copilot/fix-123": False,
    "release/v1.2.CDI-123": False,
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
    """In strict mode, accept only names that follow the naming contract."""
    result = validate_branch(branch, "--strict")
    assert (result.returncode == 0) is allowed, result.stderr


AGENT_BRANCH_CASES = {
    "copilot/fix-123": True,
    "copilot/add-parser.v2": True,
    "copilot/": False,
    "copilot/bad name": False,
    "other-bot/fix-123": False,
}


@pytest.mark.parametrize(("branch", "allowed"), AGENT_BRANCH_CASES.items())
def test_branch_validator_allows_copilot_branches_locally(
    branch: str, allowed: bool
) -> None:
    """Local commits accept Copilot cloud agent branches; the handoff does not."""
    assert (validate_branch(branch).returncode == 0) is allowed
    assert validate_branch(branch, "--strict").returncode != 0


def test_branch_validator_rejects_unknown_arguments() -> None:
    """An unknown option is a usage error rather than a silent pass."""
    assert validate_branch("feature/CDI-1.x", "--lenient").returncode == 2


def test_workflow_uses_tested_safeguards() -> None:
    """Keep the workflow wired to the filters, validator, and lease tested here."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    for safeguard in (
        f"-f {REVIEW_FILTER.relative_to(REPO_ROOT)}",
        f"-f {CHECKS_FILTER.relative_to(REPO_ROOT)}",
        f"bash {BRANCH_VALIDATOR.relative_to(REPO_ROOT)} --strict",
        CREATE_ONLY_LEASE,
    ):
        assert safeguard in workflow, f"{safeguard!r} missing from {WORKFLOW.name}"


def isolated_git_env(home: Path) -> dict[str, str]:
    """Return an environment that ignores the developer's git configuration."""
    return {
        **os.environ,
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }


def test_create_only_lease_rejects_existing_branch(tmp_path: Path) -> None:
    """Allow creating the branch but reject any later update to it."""
    env = isolated_git_env(tmp_path)
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    remote_ref = "refs/heads/handoff"

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Run git in the source repository with the isolated environment."""
        return subprocess.run(
            ["git", "-C", str(source), *args],
            env=env,
            capture_output=True,
            text=True,
            check=check,
        )

    subprocess.run(["git", "init", "-q", str(source)], env=env, check=True)
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], env=env, check=True)
    push = (
        "push",
        CREATE_ONLY_LEASE.replace('"$remote_ref:"', f"{remote_ref}:"),
        str(remote),
        f"HEAD:{remote_ref}",
    )

    (source / "example.txt").write_text("first\n")
    git("add", "example.txt")
    git("commit", "-qm", "first")
    first = git("rev-parse", "HEAD").stdout.strip()
    git(*push)

    (source / "example.txt").write_text("second\n")
    git("commit", "-qam", "second")
    rejected = git(*push, check=False)

    assert rejected.returncode != 0
    remote_head = subprocess.run(
        ["git", "--git-dir", str(remote), "rev-parse", remote_ref],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert remote_head == first
