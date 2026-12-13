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
                    "detailsUrl": "https://github.com/org/repo/actions/runs/1/job/10",
                    "status": "COMPLETED",
                    "conclusion": "SUCCESS",
                },
                {
                    "workflowName": "Check",
                    "name": "workflow-tests",
                    "detailsUrl": "https://github.com/org/repo/actions/runs/1/job/11",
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
        ([snapshot("")] * 3, "WAITING"),
        ([snapshot(""), snapshot(""), snapshot()], "INSPECT"),
        (
            [snapshot().replace("copilot-pull-request-reviewer", "someone")] * 3,
            "WAITING",
        ),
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


COPILOT_REST = {"login": "Copilot", "type": "Bot"}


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
    pr = json.loads(snapshot(review="old"))
    pr["reviews"] *= 100
    review = {
        "user": user,
        "commit_id": commit,
        "state": state,
    }
    first = [dict(review, commit_id="old")] * 100
    if state == "DISMISSED":
        pr["reviews"][0] = json.loads(snapshot())["reviews"][0]
        first[0] = dict(review, state="COMMENTED")
    with (
        patch("time.monotonic", side_effect=[0, 0, 0, 12]),
        patch(
            "subprocess.check_output",
            side_effect=[json.dumps(pr), json.dumps([first, [review]])],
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
    with (
        patch("time.monotonic", side_effect=[0, 0, 0, 15, 60, 75, 115, 120]),
        patch("time.sleep"),
        patch(
            "subprocess.check_output",
            side_effect=[
                snapshot(""),
                snapshot(""),
                subprocess.TimeoutExpired("gh", 5),
            ],
        ) as read,
    ):
        assert WATCH["wait"](8, SHA, minutes=2) == "WAITING"
        assert read.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize(
    "error",
    [
        subprocess.TimeoutExpired("gh", 30),
        subprocess.CalledProcessError(1, "gh"),
    ],
)
def test_one_failed_poll_keeps_waiting(error: subprocess.SubprocessError) -> None:
    """A single slow or failing request is skipped, and the next poll still counts."""
    with (
        patch("time.monotonic", return_value=0),
        patch("time.sleep"),
        patch(
            "subprocess.check_output", side_effect=[snapshot(""), error, snapshot()]
        ) as read,
    ):
        assert WATCH["wait"](8, SHA, minutes=10) == "INSPECT"
        assert read.call_count == 3


def test_repeated_failed_polls_raise() -> None:
    """Failures on consecutive polls end the wait so the caller reports BLOCKED."""
    error = subprocess.CalledProcessError(1, "gh")
    with (
        patch("time.monotonic", return_value=0),
        patch("time.sleep"),
        patch(
            "subprocess.check_output",
            side_effect=[error, snapshot(""), error, error, error],
        ) as read,
        pytest.raises(subprocess.CalledProcessError),
    ):
        WATCH["wait"](8, SHA, minutes=10)
    assert read.call_count == 2 + WATCH["MAX_FAILED_POLLS"]


def test_zero_minutes_failure_raises() -> None:
    """With no budget to retry, a failed request is reported at once."""
    with (
        patch(
            "subprocess.check_output",
            side_effect=subprocess.CalledProcessError(1, "gh"),
        ),
        pytest.raises(subprocess.CalledProcessError),
    ):
        WATCH["wait"](8, SHA, minutes=0)


def test_zero_minutes_reads_once() -> None:
    """A zero budget requests one snapshot without sleeping."""
    with (
        patch("subprocess.check_output", return_value=snapshot("")) as read,
        patch("time.sleep") as sleep,
    ):
        assert WATCH["wait"](8, SHA, minutes=0) == "WAITING"
        read.assert_called_once()
        sleep.assert_not_called()


def with_rerun(first: str, second: str, rerun_status: str = "COMPLETED") -> dict:
    """Return a snapshot whose workflow-tests job ran twice for the same commit."""
    pr = json.loads(snapshot())
    jobs = pr["statusCheckRollup"]
    jobs[1].update(conclusion=first, completedAt="2026-12-12T10:00:00Z")
    jobs.append(
        {
            **jobs[1],
            "detailsUrl": "https://github.com/org/repo/actions/runs/1/job/12",
            "status": rerun_status,
            "conclusion": second if rerun_status == "COMPLETED" else "",
            "completedAt": "2026-12-12T11:00:00Z",
        }
    )
    return pr


@pytest.mark.parametrize(
    ("pr", "expected"),
    [
        (with_rerun("FAILURE", "SUCCESS"), "INSPECT"),
        (with_rerun("SUCCESS", "FAILURE"), "FINDINGS"),
        (with_rerun("SUCCESS", "", rerun_status="IN_PROGRESS"), "WAITING"),
    ],
)
def test_repeated_runs_use_the_latest(pr: dict, expected: str) -> None:
    """A manual or repeated Check run is evidence, not a reason to stop."""
    assert WATCH["assess"](pr, SHA) == expected


def test_failure_is_visible_while_other_job_runs() -> None:
    """Investigate a failed job without waiting for the other job to finish."""
    pr = json.loads(snapshot(""))
    pr["statusCheckRollup"][0]["conclusion"] = "FAILURE"
    assert WATCH["assess"](pr, SHA) == "FINDINGS"


def test_overlapping_runs_cannot_combine_successes() -> None:
    """The last job to finish belongs to a run whose other job failed."""
    pr = json.loads(snapshot())
    lint, workflow = pr["statusCheckRollup"]
    lint.update(completedAt="2026-12-12T10:00:00Z", conclusion="FAILURE")
    workflow.update(completedAt="2026-12-12T11:00:00Z")
    pr["statusCheckRollup"].extend(
        [
            dict(
                lint,
                detailsUrl="/actions/runs/2/job/20",
                conclusion="SUCCESS",
                completedAt="2026-12-12T10:15:00Z",
            ),
            dict(
                workflow,
                detailsUrl="/actions/runs/2/job/21",
                conclusion="FAILURE",
                completedAt="2026-12-12T10:45:00Z",
            ),
        ]
    )
    assert WATCH["assess"](pr, SHA) == "FINDINGS"
    lint["conclusion"] = "SUCCESS"
    assert WATCH["assess"](pr, SHA) == "INSPECT"


def test_incomplete_run_cannot_borrow_another_runs_result() -> None:
    """Wait for both job results from the same run."""
    pr = json.loads(snapshot())
    job = pr["statusCheckRollup"][1]
    job.update(detailsUrl="/actions/runs/2/job/21", completedAt="2026-12-12T11:00:00Z")
    assert WATCH["assess"](pr, SHA) == "WAITING"
    job.pop("detailsUrl")
    assert WATCH["assess"](pr, SHA) == "BLOCKED"
