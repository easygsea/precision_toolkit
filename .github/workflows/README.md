# GitHub Actions Workflows

Bitbucket is the source of truth for merges, Bamboo CI, and deployment. GitHub hosts a
mirror of `main` and the space where agent-assisted changes are reviewed. These
workflows keep the mirror current, check pull requests, prepare the Copilot coding
agent, and transfer reviewed commits back to Bitbucket.

| Workflow                                            | Trigger                                                   | Purpose                                                    |
| --------------------------------------------------- | --------------------------------------------------------- | ---------------------------------------------------------- |
| [Check](check.yml)                                  | Pull request, push to `main`, manual                      | `src/check.sh` and the Apptainer workflow tests            |
| [Copilot Setup Steps](copilot-setup-steps.yml)      | Used by the Copilot coding agent; runs on its own changes | Install the toolchain the agent needs                      |
| [Bitbucket Handoff](bitbucket-handoff.yml)          | Manual, from the default branch                           | Push a reviewed GitHub PR commit to a new Bitbucket branch |
| [Sync Bitbucket to GitHub](sync-from-bitbucket.yml) | Daily at 08:00 UTC, manual                                | Force-update GitHub `main` and push tags from Bitbucket    |

Supporting files:

- [`../actions/setup-nextflow/`](../actions/setup-nextflow/action.yml): composite action
  that installs Java and the pinned Nextflow version; used by the
  `lint-and-python-tests` check (for the `nextflow-lint` hook), Copilot Setup Steps and
  `setup-workflow-tests`.
- [`../actions/setup-workflow-tests/`](../actions/setup-workflow-tests/action.yml):
  composite action that sets up Nextflow, frees runner disk space, and loads the base
  Docker image from the Actions cache, building it on a miss.
- [`../scripts/handoff-reviews.jq`](../scripts/handoff-reviews.jq) and
  [`../scripts/handoff-checks.jq`](../scripts/handoff-checks.jq): the approval and check
  filters used by the handoff. `tests/ci/test_bitbucket_handoff.py` covers them.

The end-to-end process these workflows support is described in
[Agent-assisted development](../../docs/agent-assisted-development.md).

## Check

Two jobs run on every pull request and on pushes to `main`:

- `lint-and-python-tests` installs Nextflow, then runs `src/check.sh`: pre-commit on all
  files (including the `nextflow-lint` hook), standalone, unit and CI safeguard tests.
- `workflow-tests` builds the base image (cached by the hash of `Dockerfile`,
  `pyproject.toml` and `uv.lock`) and the `apptainer.def` layer the same way Bamboo
  does, then runs `src/run_workflow_tests.sh` under Apptainer. The JUnit report is
  uploaded as the `workflow-test-results` artifact.

Each job ends with a step that runs even after a failure and calls
[`../scripts/check_summary.py`](../scripts/check_summary.py). It writes a short job
summary (the `check.sh` status and failed-test lines, or the JUnit totals and failed
tests) and emits up to ten annotations per step. `gh run view <run-id>` lists those
annotations, so agents and reviewers can see what failed without downloading logs. A
missing JUnit report is reported as an error. `tests/ci/test_check_summary.py` covers
the script.

Pushes to `main` keep the base-image cache warm, since pull request branches can restore
caches saved from `main`. The Bitbucket handoff requires `lint-and-python-tests` and
`workflow-tests` to pass on the reviewed commit, so keep both job names unchanged.

## Copilot Setup Steps

GitHub runs the `copilot-setup-steps` job before the Copilot coding agent starts,
provided the workflow is on the default branch. It installs `uv`, the project
dependencies, the pinned `ty`, `bandit` and `semgrep` versions, Java and Nextflow,
`shellcheck` and `shfmt`, and the `pre-commit` hooks. The workflow also runs when it is
changed so that edits are validated. Keep its tool versions in step with `src/check.sh`
and the setup action.

## Bitbucket Handoff

A human starts this workflow from **Actions > Bitbucket Handoff > Run workflow** on the
default branch, with the GitHub PR number, the full reviewed commit SHA, and a
confirmation checkbox. Before pushing, it verifies that:

- The PR is open, targets the default branch, comes from this repository, and its head
  is the reviewed SHA.
- The latest review from each human owner, member or collaborator approves that SHA, and
  none requests changes. Reviews from other accounts are ignored.
- The `lint-and-python-tests` and `workflow-tests` checks passed on that SHA.
- The branch name passes `.pre-commit/validate_branch_name.sh --strict`, which rejects
  `copilot/<name>` branches.
- Bitbucket `main` matches the PR base and the destination branch does not exist.

It then pushes the SHA to a new Bitbucket branch of the same name with a create-only
lease, writes the next steps to the run summary, and comments on the PR asking a
developer to open the Bitbucket PR. It never merges, updates an existing branch, or
deploys.

Configuration (repository administrator):

| Name                            | Kind     | Value                                                               |
| ------------------------------- | -------- | ------------------------------------------------------------------- |
| `BITBUCKET_HANDOFF_SSH_KEY`     | Secret   | Private key of a repository-scoped Bitbucket access key with write  |
| `BITBUCKET_HANDOFF_SSH_URL`     | Variable | `ssh://git@svn.bcgsc.ca:PORT/PATH`                                  |
| `BITBUCKET_HANDOFF_KNOWN_HOSTS` | Variable | Known-hosts line for the server, verified through a trusted channel |

See [Actions handoff](../../docs/agent-assisted-development.md#actions-handoff) for the
runner, key and branch permission requirements and the full handoff procedure.

## Sync Bitbucket to GitHub

Mirrors Bitbucket into GitHub daily at 08:00 UTC, or on demand from the Actions tab. It
fetches Bitbucket, force-pushes Bitbucket `main` to GitHub `main`, and pushes all tags.

> **Warning:** The force push discards any commit on GitHub `main` that is not in
> Bitbucket. Do not merge pull requests into GitHub `main`; transfer them with the
> handoff instead.

### Prerequisites

- Admin access on both the Bitbucket and GitHub repositories.
- A Bitbucket HTTP access token with read permission.
- GitHub Actions enabled on the repository.

### 1. Create a Bitbucket HTTP access token

1. In Bitbucket, navigate to Manage account → HTTP access tokens → Create token.
   - Token name: `GitHub Sync`
   - Project permissions: `Project read`
   - Repository permissions: `Repository read`
2. Copy the generated token.

### 2. Configure GitHub repository secrets

In GitHub, go to the repository → Settings → Secrets and variables → Actions, and
define:

- `BITBUCKET_REPO_URL`: the Bitbucket HTTPS clone URL without the scheme or credentials,
  for example `bitbucket.example.org/scm/project/repo.git`.
- `BITBUCKET_USER`: the Bitbucket username that owns the token.
- `BITBUCKET_TOKEN`: the HTTP access token created above.

> **Tip:** Set an expiry on the token and rotate it regularly.

### 3. Test a manual sync

1. Go to GitHub → Actions → **Sync Bitbucket to GitHub**.
2. Click **Run workflow**.
3. Check the logs for the fetch and push steps.

See the [GitHub Actions documentation](https://docs.github.com/en/actions) for more
help.
