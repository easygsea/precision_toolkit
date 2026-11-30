# Agent-Assisted Development

GitHub issues or CDI tickets specify agent-assisted changes; GitHub pull requests are
the working space for review. Bitbucket remains the source of truth for the final merge,
Bamboo CI, and manual deployment. The optional handoff workflow transfers a reviewed
commit; approvals, Bitbucket pull request creation, branch protection, and deployment
remain manual.

## 1. Define the change

Start with an idea, a GitHub issue, or a CDI ticket. When requirements or validation
need clarification, invoke `/grill-me` in an interactive agent session and provide the
issue or ticket link or describe the idea. The agent investigates the repository, asks
targeted questions, and summarizes the proposed specification for human confirmation.
Resolve material clinical and validation decisions before implementation; the interview
depth should match the change's risk.

After confirming the specification, record observable acceptance criteria, expected
validation, and known constraints in the existing GitHub issue or CDI ticket. For a new
GitHub issue, use the **Agent-assisted change** form. The agent updates an issue or
ticket only when authorized and able to do so; otherwise, use the approved text it
provides. Do not include patient identifiers, credentials, or other sensitive data.

One existing identifier is sufficient: use a GitHub issue number or a CDI ticket, not
necessarily both. For an issue, use its numeric number in the branch name and
`#<number>` in commit subjects. For a CDI ticket, use `CDI-<number>` in both. Never
invent an identifier. Follow [AGENTS.md](../AGENTS.md) for all repository rules,
including approvals for dependencies, containers, CI scripts, and metric definitions.

## 2. Implement and review on GitHub

Once a human confirms the specification and required clinical decisions, assign Copilot
to the GitHub issue and select the **Orchestrator** custom agent. For a CDI ticket
without a GitHub issue, start an Orchestrator session from GitHub's Agents interface and
provide the ticket and its confirmed requirements. If the agent cannot access the
ticket, provide its requirements in the session. The agent profiles must be present on
GitHub's default branch, and Copilot cloud agent and custom agents must be enabled for
the repository and account.

When a Copilot session runs on GitHub Actions, GitHub runs the
[Copilot setup steps](../.github/workflows/copilot-setup-steps.yml) before the agent
starts, provided the workflow is on the default branch. The setup installs project
dependencies, Nextflow, shell linters, and the configured `pre-commit` and `commit-msg`
Git hooks with their environments, so `src/check.sh` does not download hook tools during
the session. The hooks run for local Git commits in that checkout, but commits made
through other mechanisms may not run them; they do not replace PR or Bamboo checks.
Copilot code review uses the same setup by default in its separate environment. These
setup steps do not apply to cloud-sandbox sessions. If setup fails, Copilot may still
start; agents must report missing prerequisites and must not treat unrun checks as
passing.

The agent does not run workflow tests in its session. The `workflow-tests` job in the
**Check** workflow runs them on every PR: it builds the base image (cached by the hash
of `Dockerfile`, `pyproject.toml` and `uv.lock`) and the `apptainer.def` layer the same
way as Bamboo, then runs `tests/workflow` under Apptainer, and the Bitbucket handoff
requires it to pass.

The [Orchestrator](../.github/agents/orchestrator.md) delegates planning and
implementation to specialist agents. GitHub's built-in Copilot reviewer reviews the
draft PR, and the orchestrator evaluates its feedback against the specification and
repository rules. For behavior changes, the implementer follows the
[TDD skill](../.github/skills/tdd/SKILL.md) after a human confirms the test boundaries.
It reports exceptions such as documentation-only changes and any missing test
prerequisites. The orchestrator plans small changes itself without the planner, asks for
at most one plan revision and two implementation revisions, then escalates unresolved
decisions, missing review feedback or check results, or exhausted retries to a human.
The implementer runs `src/check.sh` locally; the orchestrator then waits for the
`lint-and-python-tests` and `workflow-tests` checks on the current PR head, treats
failures as review findings within the same revision limits, runs any
specification-specific validation, and prepares the PR with the check results using the
[PR skill](../.github/skills/pr/SKILL.md). See "Local and PR checks" in
[AGENTS.md](../AGENTS.md) for what each check covers and does not. Copilot may open a
draft PR before work or checks are complete; review the final evidence rather than
treating the existence of a PR as a pass.

Before using this review path, a repository administrator must enable automatic Copilot
code review in a branch ruleset targeting the PR's base branch. In GitHub, go to
**Settings > Rulesets**, create or update an appropriate branch ruleset, and select
**Automatically request Copilot code review**, **Review draft pull requests**, and
**Review new pushes**. Preserve existing rules and human approval requirements.
Availability, permissions, and billing depend on repository and organization settings.
See
[GitHub's configuration guide](https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review).

Reviews are asynchronous. The orchestrator must verify that a completed review applies
to the current PR head; a pending, missing, failed, or stale review is not a pass. If
the session stops before feedback arrives, a developer with repository write access can
mention `@copilot` in a PR comment to resume the custom agent, providing the current
review context and recorded revision counts. Automatic review requests do not by
themselves resume the agent. Check review comments and session logs for the current
commit, and request a review manually if the automatic request did not occur.
Copilot-created PR workflows may also require a human to approve Actions runs.

The built-in reviewer does not guarantee separate specification and standards reviews.
Missing review coverage or unresolved findings require human attention.

Agent instructions and retry limits are guidance, not deterministic enforcement. Unlike
the retired Python controller, the agent profiles do not enforce protected paths or
isolate generated code from the agent's environment. Repository owners must configure
and verify the required PR checks, branch protections, and other controls separately.
The existing `lint-and-python-tests` PR check may report skips without failing; inspect
the results and do not treat skipped or failed checks as passing.

Copilot must follow [AGENTS.md](../AGENTS.md), including human approval for
dependencies, containers, CI scripts, and metric definitions. Agent review does not
replace human review, and GitHub checks do not replace the final Bamboo build. Neither
the agent nor its instructions approve or merge PRs, transfer branches to Bitbucket, or
deploy.

A human reviews the diff against the issue and reviews the evidence. GitHub's
`workflow-tests` check catches most workflow failures before transfer, but it is not a
substitute for final Bamboo CI on your infrastructure. A PR can change `check.yml`,
`src/test_image.sh` or `src/run_workflow_tests.sh` and the check runs that changed
version, so review changes to those files with care. Do not merge the GitHub PR into
`main` as the handoff: the existing synchronization force-updates GitHub `main` from
Bitbucket. Keep the GitHub PR available for review and close it after the Bitbucket
change is merged.

## 3. Transfer the reviewed change

Choose either a manual handoff or the optional Actions workflow. Both require a
human-approved GitHub PR and a separate Bitbucket PR; neither merges or deploys the
change automatically.

### Manual handoff

1. Confirm the GitHub PR is open and its current head has human approval, with no
   outstanding changes requested. Record the full reviewed commit SHA, the GitHub PR
   link, and the issue or CDI ticket. Check the branch and commit subjects against
   [AGENTS.md](../AGENTS.md).
2. Fetch the reviewed GitHub branch and verify its tip matches the recorded SHA. Compare
   the PR's current base commit with Bitbucket `main`. If the head or base changed,
   update the branch and repeat review and validation before transfer.
3. Using authorized Bitbucket credentials, verify that the destination branch does not
   exist and push the exact reviewed SHA to a new branch. Use a create-only lease or
   another atomic create-only mechanism so a concurrent push cannot overwrite an
   existing branch. Verify the remote branch points to the reviewed SHA.
4. Open a Bitbucket PR with the GitHub PR, issue or CDI ticket, reviewed SHA, and
   validation evidence. Verify its diff matches the reviewed change and that Bamboo runs
   the full CI for that exact commit.
5. A human reviews the Bitbucket PR and CI results. Merge only after required approvals
   and checks pass; deployment remains a separate manual, team-owned step. Record the
   outcome and close the GitHub PR and issue when appropriate.

### Actions handoff

Before enabling the optional **Bitbucket Handoff** workflow, a repository administrator
must:

- Confirm the GitHub-hosted runner can reach the Bitbucket SSH endpoint. If it cannot,
  use an approved internal runner or relay after security review; do not expose the
  server or change runner configuration without approval.
- Add a repository-scoped Bitbucket SSH access key with write permission. Store its
  private key in the GitHub Actions secret `BITBUCKET_HANDOFF_SSH_KEY`; never put it in
  an issue, log, or chat. Configure the repository variable `BITBUCKET_HANDOFF_SSH_URL`
  with the Bitbucket SSH clone URL using the form `ssh://git@svn.bcgsc.ca:PORT/PATH`.
- Verify the Bitbucket server's SSH host key fingerprint through a trusted channel and
  set `BITBUCKET_HANDOFF_KNOWN_HOSTS` to its corresponding known-hosts line, including
  the correct host and port. Do not trust an unverified `ssh-keyscan`.
- Ensure Bitbucket branch permissions prevent the key from changing `main` and other
  protected branches. Check local policy: system SSH access keys may bypass
  commit-signature verification. Configure key expiry and rotation as required.
- Land the workflow and its approval filter in Bitbucket and let the existing sync put
  them on GitHub's default branch before attempting a run.

For each handoff:

1. A human reviews the GitHub PR and approves its current commit. Check the commit
   subjects and branch naming rules in [AGENTS.md](../AGENTS.md). Copilot may create a
   branch name that the handoff rejects; arrange a compliant GitHub branch and repeat
   review and validation before transferring if necessary.
2. Select **Actions > Bitbucket Handoff > Run workflow** on the default branch. Enter
   the GitHub PR number and its full reviewed commit SHA, then confirm that you
   authorize the transfer. The workflow requires a current approval for that SHA from a
   repository owner, member or collaborator, rejects their outstanding change requests,
   requires the `lint-and-python-tests` and `workflow-tests` checks to have passed on
   that SHA, and checks that the Bitbucket base matches the GitHub PR base. An
   organization member whose membership is private may appear as a contributor; make the
   membership public or have a collaborator approve.
3. The workflow pushes the exact SHA to a new Bitbucket branch with the same name as the
   GitHub branch. Its create-only lease rejects an existing branch, even if another push
   races the handoff; it never updates an existing branch. It reports the branch and SHA
   in the run summary and comments on the GitHub PR asking a developer to open the
   Bitbucket PR. If a run fails after pushing, verify the existing branch SHA before
   proceeding instead of overwriting it.
4. A developer opens the Bitbucket PR and includes the GitHub issue or CDI ticket,
   GitHub PR, commit SHA, and validation evidence. Verify the Bitbucket PR contains the
   reviewed diff and confirm Bamboo ran the full build and workflow tests for that exact
   commit. Address failures and repeat review and CI for any revised commit.
5. A human reviews and approves the Bitbucket PR under the team's policies. Merge only
   after required approvals and CI pass. Deployment remains a separate manual,
   team-owned step. Record the outcome and close the GitHub PR and issue when the team
   considers the work complete.

The scheduled Bitbucket-to-GitHub synchronization updates GitHub `main` and tags; it
does not transfer agent branches to Bitbucket. Branch protection, Copilot assignment,
repository permissions, and Bamboo plan configuration are managed outside this document
and should be verified by repository owners.
