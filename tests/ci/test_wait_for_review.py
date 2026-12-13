"""Exercise the PR watcher with simulated GitHub CLI responses."""

import json
import runpy
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

WATCH = runpy.run_path(
    str(Path(__file__).parents[2] / ".github/scripts/wait_for_review.py")
)
SHA = "a" * 40


def snapshot(result: str = "SUCCESS", review: str = SHA, head: str = SHA) -> str:
    """Return a GitHub CLI response with one variable job."""
    return json.dumps(
        {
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
                {
                    "workflowName": "Check",
                    "name": "lint-and-python-tests",
                    "status": "COMPLETED",
                    "conclusion": "SUCCESS",
                },
                {
                    "workflowName": "Check",
                    "name": "workflow-tests",
                    "status": "COMPLETED" if result else "IN_PROGRESS",
                    "conclusion": result,
                },
            ],
        }
    )


@pytest.mark.parametrize(
    ("responses", "expected"),
    [
        ([snapshot(""), snapshot()], "INSPECT"),
        ([snapshot(review="old"), snapshot()], "INSPECT"),
        ([snapshot("FAILURE", review="old")], "FINDINGS"),
        ([snapshot(head="new")], "HEAD_CHANGED"),
        ([snapshot("SKIPPED")], "BLOCKED"),
        ([snapshot(""), snapshot("")], "WAITING"),
        (
            [snapshot().replace("copilot-pull-request-reviewer", "someone")] * 2,
            "WAITING",
        ),
        ([snapshot().replace("workflowName", "other")] * 2, "WAITING"),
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
        assert sleep.call_count == (2 if expected == "WAITING" else len(responses) - 1)


def test_request_time_counts_against_budget() -> None:
    """Slow requests shorten the next sleep and never cause a late poll."""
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
        assert read.call_count == 2
        assert now == 120


def test_late_poll_uses_remaining_budget() -> None:
    """A delayed wakeup leaves only five seconds for the final request."""
    with (
        patch("time.monotonic", side_effect=[0, 0, 15, 115, 120]),
        patch("time.sleep"),
        patch(
            "subprocess.check_output",
            side_effect=[snapshot(""), subprocess.TimeoutExpired("gh", 5)],
        ) as read,
    ):
        assert WATCH["wait"](8, SHA, minutes=2) == "WAITING"
        assert read.call_args.kwargs["timeout"] == 5


def test_zero_minutes_reads_once() -> None:
    """A zero budget requests one snapshot without sleeping."""
    with (
        patch("subprocess.check_output", return_value=snapshot("")) as read,
        patch("time.sleep") as sleep,
    ):
        assert WATCH["wait"](8, SHA, minutes=0) == "WAITING"
        read.assert_called_once()
        sleep.assert_not_called()
