# Agent-Assisted Development

The reporter confirms the draft. A maintainer approves the specification and assigns
Copilot. A human reviews and merges the pull request (PR).

## Report a change

Open a GitHub issue with a fictional example. Copilot receives the report and interview
replies. Leave out patient data, credentials and other sensitive information.

The [interview](../.github/workflows/README.md#issue-interview) starts automatically.
Only new comments from the reporter, and `/retry`, trigger replies. Answer questions,
request corrections, then post `/confirm` on its own to accept the latest draft. It
becomes the issue body. Use `/stop` to switch to manual review. After a failure, a stop
or a confirmation, the reporter or a user with write access can post `/retry` on its own
to resume on the same issue.

To refine an idea before filing, use `/grill-me` in an interactive agent session.

## Maintainer approval

1. Open an issue labeled `needs maintainer review`. If there's no confirmation, finish
   the interview manually.
2. Check the draft against the report, code and tests. Resolve requirements and
   decisions. Agents treat the `Test seams` section as proposals. To confirm seams up
   front, name them in an issue comment; otherwise agents ask before writing tests.
3. Edit the [specification](../.agents/skills/grill-me/agent-work.json) in the issue
   body. `/confirm` puts it there, above a collapsed **Original report**; without a
   confirmation, add both yourself. Specify a version if needed. Otherwise the agent
   keeps a version above the PR base or bumps the base patch by one. Every PR needs a
   new changelog entry under that version.
4. Replace `needs maintainer review` with `ready for implementation`. To start work,
   **assign Copilot and select
   [Orchestrator](../.github/agents/orchestrator.agent.md)**. The label records approval
   only.

## Implementation

The Orchestrator plans small changes directly and delegates larger plans. For behavior
changes, a human confirms the test boundaries in a maintainer comment on the issue or
PR, or in the session, before the implementer writes a failing test. The issue's
`Test seams` are proposals only. Changes to dependencies, containers, CI scripts or
metric definitions require human approval.

The implementer runs targeted tests and `src/check.sh --quick`. Copilot cloud pushes the
changes to a draft PR. In Copilot CLI, the [Git hook](../.github/hooks/README.md) blocks
pushes, so a developer must push and
[open or update the PR](../README.md#creating-a-pull-request).

## Waiting for CI and review

Enable automatic Copilot review for draft PRs and new pushes in the base branch
[ruleset](https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review).
Approve Actions runs if GitHub requests it.

The Orchestrator saves a checkpoint in the PR Summary and waits for a submitted Copilot
review and both [CI checks](../.github/workflows/README.md#check) on the latest commit.
Each push requires fresh results. The limits of one plan revision and two implementation
revisions carry across pushes.

The [watcher](../.github/scripts/wait_for_review.py) waits 10 minutes by default. Use
`--minutes 0` for a snapshot or `--minutes 120` for the longest wait. If the session
stops, a developer with write access can comment **@copilot resume from the checkpoint**
on the PR. Resolve blockers or missing review evidence before proceeding.

## Review and merge

Compare the diff with the approved issue. Verify the
[PR description](../.github/pull_request_template.md), validation results and resolution
of review findings. Check that `lint-and-python-tests` and `workflow-tests` passed on
the latest commit. Inspect warnings, skips and changes to the checks themselves.

Once a human approves the current commit and all requested changes are resolved, a
maintainer merges under branch protection rules. An administrator separately selects the
[production version](../deployment/README.md).
