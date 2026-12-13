"""Wait for PR evidence in an active agent session. Never approve or modify a PR."""

import argparse
import json
import re
import subprocess
import time

JOBS = ("lint-and-python-tests", "workflow-tests")
# The longest a single GitHub CLI request may take.
REQUEST_SECONDS = 30
REVIEW_PAGE_SIZE = 100
# Consecutive failed GitHub CLI polls after which the wait stops as BLOCKED.
MAX_FAILED_POLLS = 3


def assess(pr: dict, sha: str, *, paginate: bool = False) -> str:
    """Classify a single gh pr view snapshot for the expected commit."""
    if pr["state"] != "OPEN":
        return "BLOCKED"
    if pr["headRefOid"] != sha:
        return "HEAD_CHANGED"
    runs: dict[int, list[dict]] = {}
    for job in pr["statusCheckRollup"]:
        name = job.get("name")
        if job.get("workflowName") != "Check" or name not in JOBS:
            continue
        if job["status"] in {"WAITING", "ACTION_REQUIRED"}:
            return "BLOCKED"
        match = re.search(r"/actions/runs/(\d+)(?:/|$)", job.get("detailsUrl") or "")
        if not match:
            return "BLOCKED"
        runs.setdefault(int(match[1]), []).append(job)
    active = [
        key
        for key, jobs in runs.items()
        if any(job["status"] != "COMPLETED" for job in jobs)
    ]
    if not runs or len(active) > 1:
        return "WAITING"

    # Manual runs have distinct IDs. A retry of a failed job keeps its run ID.
    def completed(job: dict) -> str:
        return job.get("completedAt") or ""

    # A sole active run can already have a failed job worth investigating.
    last = (
        active[0]
        if active
        else max(runs, key=lambda key: (max(map(completed, runs[key])), key))
    )
    results = {
        job["name"]: job["conclusion"]
        for job in sorted(runs[last], key=completed)
        if job["status"] == "COMPLETED"
    }
    for job in runs[last]:
        if job["status"] != "COMPLETED":
            results.pop(job["name"], None)
    if set(results.values()) - {"SUCCESS", "FAILURE", "TIMED_OUT"}:
        return "BLOCKED"
    if {"FAILURE", "TIMED_OUT"}.intersection(results.values()):
        return "FINDINGS"
    if all(results.get(name) == "SUCCESS" for name in JOBS):
        if paginate and len(pr["reviews"]) >= REVIEW_PAGE_SIZE:
            return "FETCH_REVIEWS"
        for review in reversed(pr["reviews"]):
            if (review.get("author") or {}).get("login") in {
                "copilot-pull-request-reviewer",
                "copilot-pull-request-reviewer[bot]",
            } and (review.get("commit") or {}).get("oid") == sha:
                if review["state"] in {"COMMENTED", "APPROVED", "CHANGES_REQUESTED"}:
                    return "INSPECT"
                break
    return "WAITING"


def rest_author(user: dict) -> dict:
    """Map a REST review user to the author gh pr view reports.

    REST names the Copilot reviewer bot "Copilot", where GraphQL says
    "copilot-pull-request-reviewer". A user account cannot pass as the bot.
    """
    if user.get("login") == "Copilot" and user.get("type") == "Bot":
        return {"login": "copilot-pull-request-reviewer"}
    return {"login": user.get("login")}


def all_reviews(number: int, timeout: float) -> list[dict]:
    """Read all reviews in chronological order, mapping REST to gh pr view fields."""
    command = [
        "gh",
        "api",
        "--paginate",
        "--slurp",
        f"repos/{{owner}}/{{repo}}/pulls/{number}/reviews?per_page={REVIEW_PAGE_SIZE}",
    ]
    pages = json.loads(subprocess.check_output(command, timeout=timeout))
    return [
        {
            "author": rest_author(review.get("user") or {}),
            "commit": {"oid": review["commit_id"]},
            "state": review["state"],
        }
        for page in pages
        for review in page
    ]


def wait(number: int, sha: str, minutes: int) -> str:
    """Poll at minute boundaries and before the deadline, or once for zero minutes.

    The last poll starts REQUEST_SECONDS before the deadline, so evidence that
    arrives in the final minute is seen and the request still ends within budget.
    A poll whose request times out or fails is skipped; MAX_FAILED_POLLS failures in
    a row raise the last error, as does any failure when ``minutes`` is zero.
    """
    start = time.monotonic()
    deadline = start + minutes * 60
    offsets = [60 * minute for minute in range(minutes)]
    if minutes:
        offsets.append(60 * minutes - REQUEST_SECONDS)
    command = [
        "gh",
        "pr",
        "view",
        str(number),
        "--json",
        "state,headRefOid,statusCheckRollup,reviews",
    ]
    failures = 0
    for offset in offsets or [0]:
        delay = start + offset - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        now = time.monotonic()
        remaining = deadline - now
        if minutes and remaining <= 0:
            break
        timeout = min(REQUEST_SECONDS, remaining) if minutes else REQUEST_SECONDS
        try:
            pr = json.loads(subprocess.check_output(command, timeout=timeout))
            status = assess(pr, sha, paginate=True)
            if status == "FETCH_REVIEWS":
                # Share the poll's timeout across both CLI calls, even for --minutes 0.
                remaining = now + timeout - time.monotonic()
                if remaining <= 0:
                    return "WAITING"
                pr["reviews"] = all_reviews(number, remaining)
                status = assess(pr, sha)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            failures += 1
            if not minutes or failures >= MAX_FAILED_POLLS:
                raise
            continue
        failures = 0
        if status != "WAITING" or not minutes:
            return status
    return "WAITING"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr", type=int)
    parser.add_argument("sha")
    parser.add_argument(
        "--minutes", type=int, choices=range(121), metavar="0..120", default=10
    )
    args = parser.parse_args()
    try:
        outcome = wait(args.pr, args.sha, args.minutes)
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        raise SystemExit(f"BLOCKED: {error}") from error
    print(outcome)
    raise SystemExit(0 if outcome == "INSPECT" else 1)
