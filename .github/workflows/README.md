# GitHub Actions Workflows

Development, review, and merges happen on GitHub. These workflows check pull requests
and prepare the Copilot coding agent.

| Workflow                                       | Trigger                                                      | Purpose                                         |
| ---------------------------------------------- | ------------------------------------------------------------ | ----------------------------------------------- |
| [Check](check.yml)                             | PR, main or release tag push, manual                         | `src/check.sh` and the Apptainer workflow tests |
| [PR Body](pr-body.yml)                         | Pull request opened, edited, reopened or pushed              | Check the body against the PR template          |
| [Copilot Setup Steps](copilot-setup-steps.yml) | Copilot session, PRs changing it or the setup action, manual | Install the toolchain the agent needs           |
| [Issue interview](interview.yml)               | New issues, reporter replies and `/retry`                    | Interview the reporter with Copilot             |

Supporting files:

- [Set up CI](../actions/setup-ci/action.yml) installs uv, the locked development
  dependencies, Java and Nextflow for lint and workflow tests and Copilot Setup Steps.
- The Orchestrator saves a checkpoint before starting the
  [PR watcher](../scripts/wait_for_review.py). The watcher checks both Check jobs and
  the Copilot review for the current PR commit immediately, then once a minute, and once
  more 30 seconds before the budget ends. When a job ran more than once, it waits for
  every run to finish and uses both jobs from the run that finished last. A retry
  replaces the earlier result for that job within the same run. After both jobs pass,
  the watcher fetches all pages if `gh pr view` returns 100 reviews. This lets it find
  the latest Copilot review for the current head. All GitHub CLI calls in a poll share a
  30-second limit. The default ten-minute budget includes GitHub CLI response time. If
  the budget expires, the agent asks a developer to resume the session. See
  [Waiting for CI and review](../../docs/agent-assisted-development.md#waiting-for-ci-and-review)
  for timeout options and how to resume.

The end-to-end process these workflows support is described in
[Agent-assisted development](../../docs/agent-assisted-development.md).

## Issue interview

The [interview workflow](interview.yml) runs from the default branch. It creates
`interview` and `needs maintainer review` as needed and preserves existing label colors
and descriptions. No manual label setup is required. Allow GitHub Actions to run the
pinned GitHub Agentic Workflows actions. The caller grants the generated workflow read
access to actions, checks, contents and pull requests, issue write access and OIDC token
issuance. Each generated job receives a subset of those grants.

Confirm that the organization providing the seat permits Copilot CLI automation for this
repository. On the account with the seat, create a
[fine-grained personal access token](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)
with your personal account as resource owner, public repositories only and the **Copilot
Requests** account permission. Grant no additional repository permissions. Save it as
the Actions repository secret `INTERVIEW_COPILOT_TOKEN` and rotate it before expiry. The
workflow uses its separate built-in token for issue updates. Anyone who can file issues
can consume the token owner's Copilot usage across multiple reports. Review budgets and
data sharing before rollout.

Plan for delays if several reports arrive together. The outer workflow queues turns per
issue, but all issues share one Copilot agent queue (`gh-aw-copilot-interview`). Only
one agent job runs at a time. A stalled job can delay replies on other issues until it
reaches its 60-minute timeout.

The assistant automatically starts an interview on new human-authored issues, including
those opened without the form. Existing threads without an interview stay untouched. If
Copilot is unavailable, the workflow posts a fallback reply and routes the report to a
maintainer.

The [script](../scripts/interview.mjs) handles confirmation, stop requests, `/retry` and
duplicate events without calling Copilot. For other turns it prepares the context for
the [agentic workflow](interview.md). GitHub Agentic Workflows manages the Copilot CLI
and threat detection. Copilot receives the issue number, title, body, reporter comments,
previous assistant content, grill-me skill and README overview. The opening turn only
asks questions. Subsequent prompts include the
[specification template](../../.agents/skills/grill-me/agent-work.json), which defines
the draft fields, order and allowed options. The agent's only GitHub tool is read-only
`issue_read` on this repository. After threat detection, a custom safe output job
validates one proposed reply before posting it. A new reporter comment or interview
reply supersedes the pending turn. Title and body edits reach Copilot on the next turn.
The fallback job checks for an unanswered turn and routes it to manual review. No model
output can assign work or approve it. Invalid drafts, a missing token, eight model turns
without confirmation, 100 comments or input over 32,000 characters route the report to
`needs maintainer review`. Check Actions logs for GitHub API failures.

Removing `interview` pauses an unfinished interview. Re-add it to resume on the
reporter's next comment. Label changes alone do not trigger a reply.

On `/confirm`, the script replaces the issue description with the confirmed draft, a
link to it and the original report as literal text in a collapsed section. Reports too
long for the description are shortened there; the description's edit history keeps the
full text. A later confirmation keeps the first collapsed report. If the update fails,
the confirmation comment says so and the handoff continues. A later `/retry` gives
Copilot the confirmed draft without the collapsed report.

Draft confirmation or a manual handoff ends the automated interview for that issue. If
you replace `needs maintainer review` with `interview` after either outcome, the
reporter's next comment restores `needs maintainer review` and removes `interview`
without a bot reply. Continue the discussion manually on the issue.

The reporter or a writer can post `/retry` alone to resume a failed, stopped or
confirmed interview here, up to three counted times. The script swaps
`needs maintainer review` back to `interview`. Copilot gets post-retry turns and can
read earlier ones. Refused retries get a short reply and don't count, nor do retries
that fail again. Issues with 99 or more comments can't be retried.

Edit `interview.md` and regenerate [interview.lock.yml](interview.lock.yml) with `gh aw`
v1.4.8 and the corresponding pinned `github/gh-aw-actions` commit. Commit both files
together.

```sh
gh aw compile interview --action-mode action --action-tag 77d9990c6365a3aec005be071518ac236abafce5
```

Run `node --test tests/ci/interview.test.mjs` for offline tests. After rollout, open an
issue with fictional data, answer a question, request a correction and reply with
`/confirm` to the draft. Verify the final comment links that draft, the issue
description holds it, the review label replaces the interview label and no agent is
assigned. Then post `/retry` and verify the interview resumes with the next question.

## Check

PRs must increase the major, minor or patch version in `pyproject.toml` relative to the
base commit and add a new changelog entry under that version. If another PR takes the
same version, update the branch and bump again.

These jobs run on every pull request and on pushes to `main`. `lint-and-python-tests`
and `workflow-tests` are the required checks:

- `lint-and-python-tests` installs Nextflow and caches pre-commit environments.
  `src/check.sh` runs pre-commit on all files, including the `nextflow-lint` hook,
  followed by standalone, unit and CI safeguard tests. The summary counts skipped pytest
  cases and hooks explicitly skipped via `SKIP`. Hooks with no matching files are
  excluded. Each affected suite and each explicitly skipped hook produces a `SKIP` line
  for the warning annotations. PNG checksum differences alone produce a warning because
  plots can render differently outside the release image.
- `image` checks the final Apptainer image cache first. A hit skips the entire build.
  Both cache keys include the runner architecture, `Dockerfile`, `pyproject.toml`,
  `uv.lock` and the
  [shared Docker and Apptainer image build script](../scripts/build_apptainer_image.sh).
  The base key ignores the toolkit's own version in both metadata files. The final key
  includes the full metadata files, `src/`, `README.md` and `apptainer.def`. Only a miss
  on both caches triggers the disk space check, Docker build and conversion to a base
  SIF. The job saves a new base immediately, then builds the final image with the
  current metadata and shares it as a one-day artifact.
- `suite` runs standalone tests in the image with two workers and strict PNG checks,
  alongside a separate runner for each workflow test file. Each runner uploads
  `results.xml` as `workflow-test-results-<index>`, even if another suite fails.
- `workflow-tests` requires a successful image job and all suite results. The local
  `src/run_workflow_tests.sh` still runs the full directory by default.

The [summary script](../scripts/check_summary.py) reads each local pytest report once in
`stats` mode to count skips and identify PNG-only failures. A missing or malformed
report fails the check. Test runners also run summary steps after failures. These steps
write a short job summary (the `check.sh` status and failed-test lines, or the JUnit
totals and failed tests) and emit up to ten annotations per step. `gh run view <run-id>`
lists those annotations, so agents and reviewers can see what failed without downloading
logs. A missing JUnit report or check log fails the summary step.
`tests/ci/test_check_summary.py` covers the script.

Pushes to `main` populate the image caches, since pull request branches can restore
caches saved from `main`. Branch rulesets and agent instructions refer to
`lint-and-python-tests` and `workflow-tests` by name, so keep both job names unchanged.

### Release the tested SIF

1. Add a new `vX.Y.Z` tag matching the version in `pyproject.toml`. Published tags
   cannot be reused.
2. On first publication, open the `precision_toolkit` package on GitHub and select
   **Package settings → Change visibility → Public**. If the anonymous pull failed,
   rerun only `verify` in GitHub Actions.
3. Review the draft release, archive, commit and SIF digests before publishing manually.

## PR Body

The [PR body checker](../scripts/check_pr_body.py) checks the sections in the
[PR template](../pull_request_template.md), the issue link, the risk scores and the
maximum revalidation level. In the Issue section, use a closing keyword such as
`Closes #7`, `Fixes: #7`, or `Closes org/repo#7` for an issue in another repository.
Write the reference as plain text outside inline code, fenced blocks and indented code
blocks.

Use exactly `**Door:** one-way` or `**Door:** two-way` on its own line. Keep the blast
radius on the same line as its label. Give each risk a unique number and use it once in
a heading such as `### Risk 1:` and once in the summary table. The checker also
recognizes `### Risk #1:`, `### **Risk** 1:`, `### __Risk 1__`, `### **Risk 1:**` and
deeper headings such as `#### Risk 1:`. Describe the risk and its controls below the
heading in prose or a separate table. The risk summary table alone does not count as a
description.

Keep the template's column names and order. The checker also accepts the shorter
headings `Risk Level` and `Revalidation`. It rejects reordered columns because swapping
Severity and Probability can change the score. For every revalidation level except
`None`, include a colon and the scope in the risk row. The maximum only needs the level.
Escape a literal pipe as `\|` to keep it inside a cell. For example,
`Informal Functional Testing: A \| B` fits in one revalidation cell.

To check a draft saved as `BODY.md`, run
`uv run python .github/scripts/check_pr_body.py BODY.md` from the repository root.

## Copilot Setup Steps

GitHub runs the `copilot-setup-steps` job before the Copilot coding agent starts,
provided the workflow is on the default branch. It installs `uv`, the project
dependencies, the pinned `ty`, `bandit` and `semgrep` versions, Java and Nextflow,
`shellcheck` and `shfmt`, and the `pre-commit` hooks. Pull requests that change this
workflow or the [shared setup action](../actions/setup-ci/action.yml) also run the setup
job.
