# GitHub Actions Workflows

These workflows check pull requests and support the
[agent-assisted process](../../docs/agent-assisted-development.md).

- [Check](check.yml) (PRs, pushes to main or release tags, manual): `src/check.sh` and
  the Apptainer workflow tests.
- [PR Body](pr-body.yml) (PR opened, edited, reopened or pushed): checks the body
  against the PR template.
- [Copilot Setup Steps](copilot-setup-steps.yml) (Copilot sessions, PRs changing it or
  the setup action, manual): installs the agent's toolchain.
- [Issue interview](interview.yml) (new issues, reporter replies, `/retry`): interviews
  the reporter with Copilot.

[Set up CI](../actions/setup-ci/action.yml) installs uv, the locked development
dependencies, Java and Nextflow. The [PR watcher](../scripts/wait_for_review.py) polls
the latest run of both Check jobs and the latest Copilot review on the current commit
about once a minute (see
[Waiting for CI and review](../../docs/agent-assisted-development.md#waiting-for-ci-and-review)).

## Issue interview

### Setup

The [workflow](interview.yml) runs from the default branch and creates the `interview`
and `needs maintainer review` labels if missing. Allow Actions to run the pinned GitHub
Agentic Workflows actions. The caller grants read access to actions, checks, contents
and pull requests, issue write access and OIDC tokens; each generated job gets a subset.

Confirm that the organization providing the Copilot seat permits Copilot CLI automation
here. On that account, create a
[fine-grained personal access token](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)
owned by your personal account, for public repositories only, with only the **Copilot
Requests** account permission. Save it as the Actions secret `INTERVIEW_COPILOT_TOKEN`
and rotate it before expiry; issue updates use the built-in token. Anyone who can file
issues spends the token owner's Copilot usage, so review budgets and data sharing first.

All issues share one Copilot agent queue (`gh-aw-copilot-interview`), one job at a time,
so simultaneous reports wait, and a stalled job can delay others until its 60-minute
timeout.

### Behavior

Interviews start on new human-authored issues, form or not, not on existing threads. If
Copilot is unavailable, a fallback reply routes the report to a maintainer.

The [script](../scripts/interview.mjs) handles `/confirm`, `/stop`, `/retry` and
duplicate events itself and prepares context for the [agentic workflow](interview.md),
which runs Copilot CLI with threat detection. Copilot sees the issue, reporter comments,
earlier assistant content, the grill-me skill and the README overview; after the opening
turn, which only asks questions, also the
[specification template](../../.agents/skills/grill-me/agent-work.json). Copilot has no
GitHub or MCP script tools, and a safe output job validates its one reply. A newer
comment or reply supersedes a pending turn; title and body edits arrive next turn. A
fallback job routes unanswered turns to manual review. No model output can assign or
approve work. Invalid drafts, a missing token, eight turns without confirmation, 100
comments or input over 32,000 characters route the report to `needs maintainer review`;
check Actions logs for API failures.

Removing `interview` pauses an interview; re-adding it resumes on the reporter's next
comment.

The first `/confirm` replaces the description with the draft, a link to it and the
original report as literal text in a collapsed section, shortened if too long (edit
history keeps it). A failed update is noted in the confirmation comment. Later
confirmations leave the description unchanged and link the new draft for a maintainer.
`/retry` sends Copilot the confirmed draft without the collapsed report if the
description matches the checksum in this issue's bot confirmation; otherwise it is a
full report.

Confirmation or manual handoff ends the interview; if `interview` is re-added, the
reporter's next comment restores `needs maintainer review` silently, so continue
manually. `/retry` alone, from the reporter or a writer, resumes a failed, stopped or
confirmed interview, swapping the labels back, up to three counted times. Copilot gets
post-retry turns and, as `history`, the most recent earlier turns that keep the input
within 32,000 characters. Refused retries get a short reply; neither they nor retries
that fail again count. Issues with 99 or more comments can't be retried.

### Changing it

Edit `interview.md` and regenerate [interview.lock.yml](interview.lock.yml) with `gh aw`
v1.4.8 and the matching pinned `github/gh-aw-actions` commit; commit both together.

```sh
gh aw compile interview --action-mode action --action-tag 77d9990c6365a3aec005be071518ac236abafce5
```

Run `node --test tests/ci/interview.test.mjs` offline. After rollout, on an issue with
fictional data, answer a question, request a correction and `/confirm`. Check that the
final comment links the draft, the description holds it, the review label replaced the
interview label and no agent is assigned. Then `/retry` and check that the next question
follows.

## Check

PRs must raise the version in `pyproject.toml` above the base commit and add a changelog
entry under it. If another PR takes the version, update the branch and bump again.

Jobs run on every pull request and push to `main`. `lint-and-python-tests` and
`workflow-tests` are the required checks; rulesets and agent instructions name them, so
keep both names.

- `lint-and-python-tests` runs `src/check.sh` (pre-commit on all files, including
  `nextflow-lint`, then standalone, unit and CI safeguard tests). Skips get `SKIP`
  warning annotations; PNG-only checksum differences warn, since plots render
  differently outside the release image.
- `image` skips the build on a final cache hit. Both cache keys cover the runner
  architecture, `Dockerfile`, `pyproject.toml`, `uv.lock` and the
  [build script](../scripts/build_apptainer_image.sh); the base key ignores the
  toolkit's own version, and the final key adds the full metadata, `src/`, `README.md`
  and `apptainer.def`. A double miss builds and saves a base SIF, then shares the final
  image as a one-day artifact.
- `suite` runs the standalone tests in the image (two workers, strict PNG checks) and
  each workflow test file on its own runner, uploading `results.xml` as
  `workflow-test-results-<index>` even if another suite fails.
- `workflow-tests` requires the image job and all suite results.

The [summary script](../scripts/check_summary.py) (tested by
`tests/ci/test_check_summary.py`) counts skips and PNG-only failures from each pytest
report; a missing or malformed report or log fails it. Summary steps run even after
failures and emit up to ten annotations per step, visible in `gh run view <run-id>`.
Pushes to `main` populate the image caches that PR branches restore.

### Release the tested SIF

1. Add a new `vX.Y.Z` tag matching `pyproject.toml`. Published tags cannot be reused.
2. On first publication, set the `precision_toolkit` package to public (**Package
   settings → Change visibility → Public**). If the anonymous pull failed, rerun only
   `verify`.
3. Review the draft release, archive, commit and SIF digests, then publish manually.

## PR Body

The [checker](../scripts/check_pr_body.py) validates the
[template](../pull_request_template.md) sections, issue link, risk scores and maximum
revalidation level. Check a draft with
`uv run python .github/scripts/check_pr_body.py BODY.md` from the repository root.

- Issue: a closing keyword such as `Closes #7`, `Fixes: #7` or `Closes org/repo#7`, as
  plain text outside inline code, fenced or indented code.
- `**Door:** one-way` or `**Door:** two-way` exactly, on its own line; the blast radius
  on the same line as its label.
- Each risk has a unique number, used once in a heading such as `### Risk 1:` and once
  in the summary table. `### Risk #1:`, `### **Risk** 1:`, `### __Risk 1__`,
  `### **Risk 1:**` and deeper headings (`#### Risk 1:`) also work. Describe the risk
  and controls below the heading; the summary table alone doesn't count.
- Keep the template's column names and order (short forms `Risk Level` and
  `Revalidation` are accepted): swapping Severity and Probability changes the score.
  Revalidation levels other than `None` need a colon and scope in the risk row; the
  maximum needs only the level. Escape literal pipes as `\|`, e.g.
  `Informal Functional Testing: A \| B`.

## Copilot Setup Steps

Before the Copilot coding agent starts, GitHub runs `copilot-setup-steps` from the
default branch. It installs `uv`, the project dependencies, pinned `ty`, `bandit` and
`semgrep`, Java, Nextflow, `shellcheck`, `shfmt` and the `pre-commit` hooks. PRs that
change it or the [setup action](../actions/setup-ci/action.yml) also run it.
