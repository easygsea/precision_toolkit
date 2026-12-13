"""Wait for PR evidence in an active agent session. Never approve or modify a PR."""

import argparse
import json
import subprocess
import time

JOBS = ("lint-and-python-tests", "workflow-tests")
# The longest a single GitHub CLI request may take.
REQUEST_SECONDS = 30


def assess(pr: dict, sha: str) -> str:
    """Classify a single gh pr view snapshot for the expected commit."""
    if pr["state"] != "OPEN":
        return "BLOCKED"
    if pr["headRefOid"] != sha:
        return "HEAD_CHANGED"
    runs: dict[str, list[dict]] = {}
    for job in pr["statusCheckRollup"]:
        name = job.get("name")
        if job.get("workflowName") != "Check" or name not in JOBS:
            continue
        if job["status"] in {"WAITING", "ACTION_REQUIRED"}:
            return "BLOCKED"
        runs.setdefault(name, []).append(job)
    # A manual or repeated run adds another entry for the same job: wait while any
    # is unfinished, then use the one that finished last.
    results = {}
    for name, jobs in runs.items():
        if any(job["status"] != "COMPLETED" for job in jobs):
            results[name] = "PENDING"
        else:
            latest = max(jobs, key=lambda job: job.get("completedAt") or "")
            results[name] = latest["conclusion"]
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
    """Poll at minute boundaries and before the deadline, or once for zero minutes.

    The last poll starts REQUEST_SECONDS before the deadline, so evidence that
    arrives in the final minute is seen and the request still ends within budget.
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
    for offset in offsets or [0]:
        delay = start + offset - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        remaining = deadline - time.monotonic()
        if minutes and remaining <= 0:
            break
        timeout = min(REQUEST_SECONDS, remaining) if minutes else REQUEST_SECONDS
        try:
            raw = subprocess.check_output(command, timeout=timeout)
        except subprocess.TimeoutExpired:
            if minutes and time.monotonic() >= deadline:
                return "WAITING"
            raise
        status = assess(json.loads(raw), sha)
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
