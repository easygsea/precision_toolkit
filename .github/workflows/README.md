# GitHub Actions Workflows

Development, review, and merges happen on GitHub. These workflows check pull requests
and prepare the Copilot coding agent.

| Workflow                                       | Trigger                                                   | Purpose                                         |
| ---------------------------------------------- | --------------------------------------------------------- | ----------------------------------------------- |
| [Check](check.yml)                             | Pull request, push to `main`, manual                      | `src/check.sh` and the Apptainer workflow tests |
| [PR Body](pr-body.yml)                         | Pull request opened, edited, reopened or pushed           | Check the body against the PR template          |
| [Copilot Setup Steps](copilot-setup-steps.yml) | Used by the Copilot coding agent; runs on its own changes | Install the toolchain the agent needs           |

Supporting files:

- [`../actions/setup-nextflow/`](../actions/setup-nextflow/action.yml): composite action
  that installs Java and the pinned Nextflow version; used by the
  `lint-and-python-tests` check (for the `nextflow-lint` hook), Copilot Setup Steps and
  `setup-workflow-tests`.
- [`../actions/setup-workflow-tests/`](../actions/setup-workflow-tests/action.yml):
  composite action that sets up Nextflow, frees runner disk space, and loads the base
  Docker image from the Actions cache, building it on a miss.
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

## Check

Two jobs run on every pull request and on pushes to `main`:

- `lint-and-python-tests` installs Nextflow, then runs `src/check.sh`: pre-commit on all
  files (including the `nextflow-lint` hook), standalone, unit and CI safeguard tests.
  The summary counts skipped pytest cases and hooks explicitly skipped via `SKIP`. Hooks
  with no matching files are excluded. Each affected suite and each explicitly skipped
  hook produces a `SKIP` line for the warning annotations. PNG checksum differences
  alone produce a warning because plots can render differently outside the release
  image.
- `workflow-tests` builds the base image (cached by the hash of `Dockerfile`,
  `pyproject.toml` and `uv.lock`) and the `apptainer.def` layer the same way Bamboo
  does. It runs the standalone tests inside that image, where a PNG checksum mismatch
  fails the job, then runs `src/run_workflow_tests.sh` under Apptainer. The JUnit
  reports are uploaded as the `workflow-test-results` artifact.

Each job ends with a step that runs even after a failure and calls
[`../scripts/check_summary.py`](../scripts/check_summary.py). It writes a short job
summary (the `check.sh` status and failed-test lines, or the JUnit totals and failed
tests) and emits up to ten annotations per step. `gh run view <run-id>` lists those
annotations, so agents and reviewers can see what failed without downloading logs. A
missing JUnit report is reported as an error. `tests/ci/test_check_summary.py` covers
the script.

Pushes to `main` keep the base-image cache warm, since pull request branches can restore
caches saved from `main`. Branch rulesets and agent instructions refer to
`lint-and-python-tests` and `workflow-tests` by name, so keep both job names unchanged.

## PR Body

The [PR body checker](../scripts/check_pr_body.py) checks the sections in the
[PR template](../pull_request_template.md), the issue link, the risk scores and the
maximum revalidation level. In the Issue section, use a closing keyword such as
`Closes #7`, `Fixes: #7`, or `Closes org/repo#7` for an issue in another repository.
Write the reference as plain text outside inline code, fenced blocks and indented code
blocks.

Keep the blast radius on the same line as its label. Give each risk a unique number and
use it once in a heading such as `### Risk 1:` and once in the summary table. The
checker also recognizes `### Risk #1:`, `### **Risk** 1:`, `### __Risk 1__`,
`### **Risk 1:**` and deeper headings such as `#### Risk 1:`. Describe the risk and its
controls below the heading in prose or a populated table.

Keep the risk summary columns in template order (Risk #, Severity, Probability,
Detectability, Risk Level, Revalidation). The checker rejects reordered columns because
swapping Severity and Probability can change the score. For every revalidation level
except `None`, include a colon and the scope in the risk row. The maximum only needs the
level. Escape a literal pipe as `\|` to keep it inside a cell. For example,
`Informal Functional Testing: A \| B` fits in one revalidation cell.

To check a draft saved as `BODY.md`, run
`uv run python .github/scripts/check_pr_body.py BODY.md` from the repository root.

## Copilot Setup Steps

GitHub runs the `copilot-setup-steps` job before the Copilot coding agent starts,
provided the workflow is on the default branch. It installs `uv`, the project
dependencies, the pinned `ty`, `bandit` and `semgrep` versions, Java and Nextflow,
`shellcheck` and `shfmt`, and the `pre-commit` hooks. The workflow also runs when it is
changed so that edits are validated. Keep its tool versions in step with `src/check.sh`
and the setup action.
