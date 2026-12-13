"""Exercise the PR watcher with simulated GitHub CLI responses."""

import json
import runpy
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

WATCH = runpy.run_path(
    str(Path(__file__).parents[2] / ".github/scripts/wait_for_review.py")
)
SHA = "a" * 40
COPILOT_REST = {"login": "Copilot", "type": "Bot"}


def job(name: str, run: int = 1, conclusion: str = "SUCCESS", **fields: str) -> dict:
    """Return one Check job of ``run``; an empty conclusion means still running."""
    return {
        "workflowName": "Check",
        "name": name,
        "detailsUrl": f"https://github.com/org/repo/actions/runs/{run}/job/{len(name)}",
        "status": "COMPLETED" if conclusion else "IN_PROGRESS",
        "conclusion": conclusion,
        **fields,
    }


def pr(result: str = "SUCCESS", review: str = SHA, head: str = SHA) -> dict:
    """Return a snapshot whose workflow-tests job concluded with ``result``."""
    return {
        "state": "OPEN",
        "headRefOid": head,
        "reviews": [
            {
                "author": {"login": "copilot-pull-request-reviewer"},
                "commit": {"oid": review},
                "state": "COMMENTED",
            }
        ],
        "statusCheckRollup": [
            job("lint-and-python-tests"),
            job("workflow-tests", conclusion=result),
        ],
    }


def snapshot(*args: str, **kwargs: str) -> str:
    """Return ``pr(...)`` as the GitHub CLI prints it."""
    return json.dumps(pr(*args, **kwargs))


def polls(*responses: object, now: tuple[float, ...] = ()) -> tuple[Any, Any, Any]:
    """Patch the clock, which reads ``now`` in turn or else 0, sleep and the CLI."""
    clock = (
        patch("time.monotonic", side_effect=list(now))
        if now
        else patch("time.monotonic", return_value=0)
    )
    return (
        clock,
        patch("time.sleep"),
        patch("subprocess.check_output", side_effect=list(responses)),
    )


@pytest.mark.parametrize(
    ("responses", "expected"),
    [
        ([snapshot(""), snapshot()], "INSPECT"),
        ([snapshot(review="old"), snapshot()], "INSPECT"),
        ([snapshot("FAILURE", review="old")], "FINDINGS"),
        ([snapshot(head="new")], "HEAD_CHANGED"),
        ([snapshot("SKIPPED")], "BLOCKED"),
        ([snapshot("")] * 3, "WAITING"),
        ([snapshot(""), snapshot(""), snapshot()], "INSPECT"),
        ([snapshot().replace("copilot-pull-request-reviewer", "x")] * 3, "WAITING"),
        ([snapshot().replace("workflowName", "other")] * 3, "WAITING"),
    ],
)
def test_wait(responses: list[str], expected: str) -> None:
    """Wait only for pending evidence and never infer approval."""
    with (
        patch("subprocess.check_output", side_effect=responses) as read,
        patch("time.sleep") as sleep,
    ):
        assert WATCH["wait"](8, SHA, minutes=2) == expected
        assert read.call_count == len(responses)
        assert sleep.call_count == len(responses) - 1


@pytest.mark.parametrize(
    ("commit", "state", "user", "expected"),
    [
        (SHA, "COMMENTED", COPILOT_REST, "INSPECT"),
        (SHA, "COMMENTED", {"login": "copilot-pull-request-reviewer[bot]"}, "INSPECT"),
        (SHA, "COMMENTED", {"login": "Copilot", "type": "User"}, "WAITING"),
        ("old", "COMMENTED", COPILOT_REST, "WAITING"),
        (SHA, "DISMISSED", COPILOT_REST, "WAITING"),
    ],
)
def test_review_after_first_page(
    commit: str, state: str, user: dict, expected: str
) -> None:
    """A later review supersedes earlier evidence only on its own head."""
    snap = pr(review="old")
    snap["reviews"] *= 100
    review = {"user": user, "commit_id": commit, "state": state}
    first = [dict(review, commit_id="old")] * 100
    if state == "DISMISSED":
        snap["reviews"][0] = pr()["reviews"][0]
        first[0] = dict(review, state="COMMENTED")
    with (
        patch("time.monotonic", side_effect=[0, 0, 0, 12]),
        patch(
            "subprocess.check_output",
            side_effect=[json.dumps(snap), json.dumps([first, [review]])],
        ) as read,
    ):
        assert WATCH["wait"](8, SHA, minutes=0) == expected
    assert read.call_args.kwargs["timeout"] == 18
    command = read.call_args.args[0]
    assert "--paginate" in command and "--slurp" in command
    assert any("/pulls/8/reviews" in arg for arg in command)


def test_request_time_counts_against_budget() -> None:
    """Slow requests shorten the next sleep, and the last poll ends by the deadline."""
    now = 0.0

    def advance(seconds: float) -> None:
        nonlocal now
        now += seconds

    def pending(*args: object, **kwargs: object) -> str:
        advance(15)
        return snapshot("")

    with (
        patch("time.monotonic", side_effect=lambda: now),
        patch("time.sleep", side_effect=advance),
        patch("subprocess.check_output", side_effect=pending) as read,
    ):
        assert WATCH["wait"](8, SHA, minutes=2) == "WAITING"
        assert read.call_count == 3
        assert now == 105


def test_late_poll_uses_remaining_budget() -> None:
    """A delayed wakeup leaves only five seconds for the final request."""
    clock, sleep, gh = polls(
        snapshot(""),
        snapshot(""),
        subprocess.TimeoutExpired("gh", 5),
        now=(0, 0, 0, 15, 60, 75, 115, 120),
    )
    with clock, sleep, gh as read:
        assert WATCH["wait"](8, SHA, minutes=2) == "WAITING"
        assert read.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize(
    "error",
    [subprocess.TimeoutExpired("gh", 30), subprocess.CalledProcessError(1, "gh")],
)
def test_one_failed_poll_keeps_waiting(error: subprocess.SubprocessError) -> None:
    """A single slow or failing request is skipped, and the next poll still counts."""
    clock, sleep, gh = polls(snapshot(""), error, snapshot())
    with clock, sleep, gh as read:
        assert WATCH["wait"](8, SHA, minutes=10) == "INSPECT"
        assert read.call_count == 3


def test_repeated_failed_polls_raise() -> None:
    """Failures on consecutive polls end the wait so the caller reports BLOCKED."""
    error = subprocess.CalledProcessError(1, "gh")
    clock, sleep, gh = polls(error, snapshot(""), error, error, error)
    with clock, sleep, gh as read, pytest.raises(subprocess.CalledProcessError):
        WATCH["wait"](8, SHA, minutes=10)
    assert read.call_count == 2 + WATCH["MAX_FAILED_POLLS"]


def test_zero_minutes_reads_once() -> None:
    """A zero budget requests one snapshot without sleeping, and reports a failure."""
    error = subprocess.CalledProcessError(1, "gh")
    with (
        patch("subprocess.check_output", side_effect=[snapshot(""), error]) as read,
        patch("time.sleep") as sleep,
    ):
        assert WATCH["wait"](8, SHA, minutes=0) == "WAITING"
        read.assert_called_once()
        with pytest.raises(subprocess.CalledProcessError):
            WATCH["wait"](8, SHA, minutes=0)
        sleep.assert_not_called()


def with_rerun(first: str, second: str) -> dict:
    """Return a snapshot whose workflow-tests job ran twice for the same commit."""
    snap = pr()
    jobs = snap["statusCheckRollup"]
    jobs[1].update(conclusion=first, completedAt="2026-12-12T10:00:00Z")
    rerun = job("workflow-tests", conclusion=second, completedAt="2026-12-12T11:00:00Z")
    jobs.append(dict(rerun, detailsUrl=rerun["detailsUrl"] + "2"))
    return snap


def failing_lint_while_tests_run() -> dict:
    """Return a snapshot whose lint job failed while workflow-tests still runs."""
    snap = pr("")
    snap["statusCheckRollup"][0]["conclusion"] = "FAILURE"
    return snap


@pytest.mark.parametrize(
    ("snap", "expected"),
    [
        (with_rerun("FAILURE", "SUCCESS"), "INSPECT"),
        (with_rerun("SUCCESS", "FAILURE"), "FINDINGS"),
        (with_rerun("SUCCESS", ""), "WAITING"),
        (failing_lint_while_tests_run(), "FINDINGS"),
    ],
)
def test_assess(snap: dict, expected: str) -> None:
    """Use the latest of repeated runs, and report a failure without waiting."""
    assert WATCH["assess"](snap, SHA) == expected


def test_overlapping_runs_cannot_combine_successes() -> None:
    """The last job to finish belongs to a run whose other job failed."""
    snap = pr()
    lint, workflow = snap["statusCheckRollup"]
    lint.update(completedAt="2026-12-12T10:00:00Z", conclusion="FAILURE")
    workflow.update(completedAt="2026-12-12T11:00:00Z")
    snap["statusCheckRollup"] += [
        job("lint-and-python-tests", 2, completedAt="2026-12-12T10:15:00Z"),
        job("workflow-tests", 2, "FAILURE", completedAt="2026-12-12T10:45:00Z"),
    ]
    assert WATCH["assess"](snap, SHA) == "FINDINGS"
    lint["conclusion"] = "SUCCESS"
    assert WATCH["assess"](snap, SHA) == "INSPECT"


def test_incomplete_run_cannot_borrow_another_runs_result() -> None:
    """Wait for both job results from the same run."""
    snap = pr()
    workflow = snap["statusCheckRollup"][1]
    workflow.update(job("workflow-tests", 2, completedAt="2026-12-12T11:00:00Z"))
    assert WATCH["assess"](snap, SHA) == "WAITING"
    workflow.pop("detailsUrl")
    assert WATCH["assess"](snap, SHA) == "BLOCKED"
