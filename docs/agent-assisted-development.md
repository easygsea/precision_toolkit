# Agent-Assisted Development

GitHub issues specify agent-assisted changes; GitHub pull requests are where changes are
reviewed and merged. Approvals, merges, branch protection, and deployment remain human
decisions.

## 1. Define the change

Anyone who can open an issue can use **Report a problem or suggest a change**. Describe
the problem using fictional examples. Never include patient data, credentials or other
sensitive information.

The assistant automatically replies to new issues opened by people, including issues
created outside the form. GitHub Copilot receives the report and interview replies.
Reply in a new comment as the original reporter. Describe corrections to get a revised
draft, or reply with `/confirm` alone to confirm the latest draft. Use `/stop` for
manual review. The assistant ignores other commenters and edits do not trigger a reply.

After `/confirm`, the bot leaves the original report in place and sends the issue for
[maintainer approval](#maintainer-approval). Reporter confirmation alone never
authorizes implementation. For workflow configuration, see the
[interview setup](../.github/workflows/README.md#issue-interview).

For an interactive session outside GitHub, start with an idea or a GitHub issue. When
requirements or validation need clarification, invoke `/grill-me` in an interactive
agent session and provide the issue link or describe the idea. The agent investigates
the repository, asks targeted questions, and summarizes the proposed specification for
human confirmation. Resolve material clinical and validation decisions before
implementation; the interview depth should match the change's risk.

### Maintainer approval

Open an issue labeled `needs maintainer review`. In the conversation after the
reporter's `/confirm`, find the bot's “Reporter confirmed **this draft**” comment. Click
**this draft** to jump to the exact **GitHub Copilot · draft** comment the reporter
confirmed. The comment contains the completed draft. `agent-work.json` supplies the
template only.

Incomplete interviews also receive this label. If there is no confirmation comment,
finish clarifying the requirements with the reporter before approval.

1. Compare the draft with the original report. Check the acceptance criteria, validation
   plan, and constraints against the code and tests. Resolve blockers with the
   appropriate experts. Record only human-confirmed test boundaries under
   `Test seams - confirmed`.
2. Put the approved specification at the top of the existing issue body using the
   [shared specification template](../.agents/skills/grill-me/agent-work.json). Preserve
   the original report below it in a collapsible **Original report** section. The
   approved specification in the issue body governs implementation. Keep patient
   identifiers, credentials, and other sensitive data out of the issue.
3. Once approved and unblocked, manually replace `needs maintainer review` with
   `ready for implementation` in the issue's **Labels** menu. If needed, create the
   label once under **Issues → Labels → New label**. The label records maintainer
   approval. It does not assign Copilot or start work.

Specify a version in the issue to override the default patch bump. The agent keeps an
existing valid bump when the issue omits the version.

Use a branch like `improvement/11.update_ci` and `#<number>` in commit subjects. Never
invent an identifier. Changes to dependencies, containers, CI scripts, and metric
definitions need human approval; `src/check.sh` and the Git hooks enforce the other
repository rules.

## 2. Implement and review on GitHub

When ready to start work on an issue labeled `ready for implementation`, manually assign
Copilot and select the **Orchestrator** custom agent. The agent profiles must be present
on GitHub's default branch, and Copilot cloud agent and custom agents must be enabled
for the repository and account.

When a Copilot session runs on GitHub Actions, GitHub runs the
[Copilot setup steps](../.github/workflows/copilot-setup-steps.yml) before the agent
starts, provided the workflow is on the default branch. The setup installs project
dependencies, Nextflow, shell linters, and the configured `pre-commit` and `commit-msg`
Git hooks with their environments, so `src/check.sh` does not download hook tools during
the session. The hooks run for local Git commits in that checkout, but commits made
through other mechanisms may not run them; they do not replace pull request checks.
Copilot code review uses the same setup by default in its separate environment. These
setup steps do not apply to cloud-sandbox sessions. If setup fails, Copilot may still
start; agents must report missing prerequisites and must not treat unrun checks as
passing.

The agent does not run workflow tests in its session. The `workflow-tests` job in the
**Check** workflow runs them on every PR. It reuses the finished Apptainer image when
the [image inputs](../.github/workflows/README.md#check) match. On a miss it builds the
image with the shared builder. A PR should not be merged until the tests pass.

The [Orchestrator](../.github/agents/orchestrator.agent.md) delegates planning and
implementation to specialist agents. GitHub's built-in Copilot reviewer reviews the
draft PR, and the orchestrator evaluates its feedback against the specification and
repository rules. For behavior changes, the implementer follows the test-first approach
after a human confirms the test boundaries. It reports exceptions such as
documentation-only changes and any missing test prerequisites. The orchestrator plans
small changes itself without the planner, asks for at most one plan revision and two
implementation revisions, then escalates unresolved decisions, missing review feedback
or check results, or exhausted retries to a human. The implementer runs
`src/check.sh --quick` locally and targets affected standalone tests; the orchestrator
then waits for the `lint-and-python-tests` and `workflow-tests` checks on the current PR
head, treats failures as review findings within the same revision limits, runs any
specification-specific validation, and prepares the PR with the check results using the
[PR template](../.github/pull_request_template.md). Follow the
[create-pr skill](../.agents/skills/create-pr/SKILL.md) or the
[manual instructions](../README.md#creating-a-pull-request). See
[GitHub Actions workflows](../.github/workflows/README.md) for what each check covers.
Copilot may open a draft PR before work or checks are complete; review the final
evidence rather than treating the existence of a PR as a pass.

Before using this review path, a repository administrator must enable automatic Copilot
code review in a branch ruleset targeting the PR's base branch. In GitHub, go to
**Settings > Rulesets**, create or update an appropriate branch ruleset, and select
**Automatically request Copilot code review**, **Review draft pull requests**, and
**Review new pushes**. Preserve existing rules and human approval requirements.
Availability, permissions, and billing depend on repository and organization settings.
See
[GitHub's configuration guide](https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review).

### Waiting for CI and review

The orchestrator saves the issue, full head SHA, revision counts, next action and
blockers in the PR Summary before waiting. With an authenticated GitHub CLI, the
[read-only watcher](../.github/scripts/wait_for_review.py) checks once per minute for
ten minutes by default. For a longer active session, use
`uv run --locked python .github/scripts/wait_for_review.py <pr> <full-head-sha> --minutes 120`.
Use `--minutes 0` for one snapshot. For PRs with 100 or more reviews, the watcher also
uses `gh api --paginate --slurp` to check reviews beyond the first page. Use a GitHub
CLI version that supports both flags.

A failed check can trigger investigation immediately. Only two successful Check jobs and
a submitted Copilot review for that commit trigger INSPECT. The agent must then read the
evidence and verify the current head. A new commit invalidates prior evidence and
retains the revision counts.

When the wait expires or a session ends, a developer with write access can mention
`@copilot` on the PR and ask it to resume from the checkpoint. Automatic review requests
alone do not restart a stopped agent. If the checkpoint is incomplete, reconcile it with
the session history before continuing. Copilot-created PR workflows may also require a
human to approve Actions runs.

The built-in reviewer does not guarantee separate specification and standards reviews.
Missing review coverage or unresolved findings require human attention.

Agent instructions and retry limits are guidance, not deterministic enforcement. Unlike
the retired Python controller, the agent profiles do not enforce protected paths or
isolate generated code from the agent's environment. Repository owners must configure
and verify the required PR checks, branch protections, and other controls separately.
The existing `lint-and-python-tests` PR check may report skips without failing; inspect
the results and do not treat skipped or failed checks as passing.

Copilot must get human approval for dependencies, containers, CI scripts, and metric
definitions. Agent review does not replace human review. Neither the agent nor its
instructions approve or merge PRs, or deploy.

A human reviews the diff against the issue and reviews the evidence. A PR can change
`check.yml`, `src/test_image.sh` or `src/run_workflow_tests.sh` and the check runs that
changed version, so review changes to those files with care.

## 3. Merge on GitHub

1. Confirm the PR's current head has human approval, with no outstanding changes
   requested, and that `lint-and-python-tests` and `workflow-tests` passed on that exact
   commit. Inspect their warnings and skips rather than relying on the green status.
2. Check commit subjects locally. CI validates branch names and version bumps.
3. A human merges the PR under the branch protection and review rules configured for
   `main`, then closes the issue when the team considers the work complete.

Deployment remains a separate manual, team-owned step; see
[deployment/README.md](../deployment/README.md). Branch protection, Copilot assignment,
and repository permissions are managed outside this document and should be verified by
repository owners.
