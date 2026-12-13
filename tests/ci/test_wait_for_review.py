"""Exercise the PR watcher with simulated GitHub CLI responses."""

import json
import runpy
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
        assert WATCH["wait"](8, SHA, attempts=2) == expected
        assert read.call_count == len(responses)
        assert sleep.call_count == len(responses) - 1
