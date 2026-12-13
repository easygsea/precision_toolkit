# GitHub Actions Workflows

Development, review, and merges happen on GitHub. These workflows check pull requests
and prepare the Copilot coding agent.

| Workflow                                       | Trigger                                                   | Purpose                                         |
| ---------------------------------------------- | --------------------------------------------------------- | ----------------------------------------------- |
| [Check](check.yml)                             | Pull request, push to `main`, manual                      | `src/check.sh` and the Apptainer workflow tests |
| [PR Body](pr-body.yml)                         | Pull request opened, edited, reopened or pushed           | Check the body against the PR template          |
| [Copilot Setup Steps](copilot-setup-steps.yml) | Copilot session, workflow or setup action changes, manual | Install the toolchain the agent needs           |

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

## Check

Two required checks run on every pull request and on pushes to `main`:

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
  [Bamboo builder](../../deployment/bamboo/01-build-setup/05.build_apptainer_image.sh).
  The final image key also includes `src/`, `README.md` and `apptainer.def`. When only
  those files change, `src/test_image.sh` can reuse the cached base SIF and rebuild just
  the final image. Only a miss on both caches triggers the disk space check, Docker
  build and conversion to a base SIF. The job shares the final image with the test
  runners as a one-day artifact.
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
`shellcheck` and `shfmt`, and the `pre-commit` hooks. Pushes and pull requests that
change this workflow or the [shared setup action](../actions/setup-ci/action.yml) also
run the setup job.
