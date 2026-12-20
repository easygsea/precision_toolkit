# Agent-Assisted Development

The reporter confirms the draft, a maintainer approves the specification and assigns
Copilot, and a human reviews and merges the pull request (PR).

## Report a change

Open a GitHub issue with a fictional example, without patient data, credentials or other
sensitive information: Copilot reads it. To refine an idea first, use `/grill-me` in an
interactive agent session.

The [interview](../.github/workflows/README.md#issue-interview) starts automatically and
answers only new reporter comments and `/retry`. Answer questions, request corrections,
then post `/confirm` alone to make the latest draft the issue body, or `/stop` for
manual review. After a failure, stop or confirmation, the reporter or a writer can post
`/retry` alone to resume.

## Maintainer approval

1. Open an issue labeled `needs maintainer review`; without a confirmation, finish the
   interview manually.
2. Check the draft against the report, code and tests, and resolve requirements and
   decisions. `Test seams` are proposals: confirm seams in an issue comment, or agents
   ask before writing tests.
3. Edit the [specification](../.agents/skills/grill-me/agent-work.json) in the issue
   body, above a collapsed **Original report** (`/confirm` adds both; otherwise add
   them). Specify a version if needed; otherwise the agent keeps one above the PR base
   or bumps the base patch. Every PR needs a new changelog entry under it.
4. Replace `needs maintainer review` with `ready for implementation` (approval only),
   then **assign Copilot and select
   [Orchestrator](../.github/agents/orchestrator.agent.md)** to start.

## Implementation

The Orchestrator plans small changes itself and delegates larger ones. For behavior
changes, a human confirms test boundaries (in a maintainer comment on the issue or PR,
or in the session) before the implementer writes a failing test. Changes to
dependencies, containers, CI scripts or metric definitions need human approval.

The implementer runs targeted tests and `src/check.sh --quick`. Copilot cloud pushes to
a draft PR. In Copilot CLI, the agent may `git push` to the PR branch if authorized and
verifies the remote head; the [Git hook](../.github/hooks/README.md) blocks unsafe
pushes.

## Waiting for CI and review

Enable automatic Copilot review of draft PRs and new pushes in the base branch
[ruleset](https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review),
and approve Actions runs if asked.

The Orchestrator saves a checkpoint in the PR Summary, then waits for a submitted
Copilot review and both [CI checks](../.github/workflows/README.md#check) on the latest
commit; each push needs fresh results. One plan revision and two implementation
revisions are allowed across pushes. The
[watcher](../.github/scripts/wait_for_review.py) waits 10 minutes by default, including
GitHub CLI time (`--minutes 0` for a snapshot, `--minutes 120` at most). If the session
stops, a writer can comment **@copilot resume from the checkpoint** on the PR after
resolving blockers or missing review evidence.

## Review and merge

Compare the diff with the approved issue. Verify the
[PR description](../.github/pull_request_template.md), validation results, resolved
review findings and that `lint-and-python-tests` and `workflow-tests` passed on the
latest commit. Inspect warnings, skips and changes to the checks. Once a human approves
the current commit and requested changes are resolved, a maintainer merges under branch
protection. An administrator separately selects the
[production version](../deployment/README.md).
