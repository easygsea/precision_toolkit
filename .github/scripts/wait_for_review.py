"""Wait for PR evidence in an active agent session. Never approve or modify a PR."""

import argparse
import json
import subprocess
import time

JOBS = ("lint-and-python-tests", "workflow-tests")


def assess(pr: dict, sha: str) -> str:
    """Classify a single gh pr view snapshot for the expected commit."""
    if pr["state"] != "OPEN":
        return "BLOCKED"
    if pr["headRefOid"] != sha:
        return "HEAD_CHANGED"
    results = {}
    for job in pr["statusCheckRollup"]:
        name = job.get("name")
        if job.get("workflowName") != "Check" or name not in JOBS:
            continue
        if name in results or job["status"] in {"WAITING", "ACTION_REQUIRED"}:
            return "BLOCKED"
        if job["status"] == "COMPLETED":
            results[name] = job["conclusion"]
        else:
            results[name] = "PENDING"
    if set(results.values()) - {"SUCCESS", "PENDING", "FAILURE", "TIMED_OUT"}:
        return "BLOCKED"
    if {"FAILURE", "TIMED_OUT"}.intersection(results.values()):
        return "FINDINGS"
    if all(results.get(name) == "SUCCESS" for name in JOBS):
        for review in reversed(pr["reviews"]):
            if (review.get("author") or {}).get("login") in {
                "copilot-pull-request-reviewer",
                "copilot-pull-request-reviewer[bot]",
            } and (review.get("commit") or {}).get("oid") == sha:
                if review["state"] in {"COMMENTED", "APPROVED", "CHANGES_REQUESTED"}:
                    return "INSPECT"
                break
    return "WAITING"


def wait(number: int, sha: str, minutes: int) -> str:
    """Poll at minute boundaries within the budget, or once for zero minutes."""
    start = time.monotonic()
    deadline = start + minutes * 60
    command = [
        "gh",
        "pr",
        "view",
        str(number),
        "--json",
        "state,headRefOid,statusCheckRollup,reviews",
    ]
    for minute in range(max(1, minutes)):
        remaining = deadline - time.monotonic()
        if minutes and remaining <= 0:
            break
        timeout = min(30, remaining) if minutes else 30
        try:
            raw = subprocess.check_output(command, timeout=timeout)
        except subprocess.TimeoutExpired:
            if minutes and time.monotonic() >= deadline:
                return "WAITING"
            raise
        status = assess(json.loads(raw), sha)
        if status != "WAITING" or not minutes:
            return status
        delay = start + (minute + 1) * 60 - time.monotonic()
        if delay > 0:
            time.sleep(delay)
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
