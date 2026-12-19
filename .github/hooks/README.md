# Agent hook

[`agent-guard.json`](./agent-guard.json) runs
[`agent-guard.sh`](./scripts/agent-guard.sh) before shell commands and file edits, for
both the Copilot CLI `preToolUse` event and the `PreToolUse` event, and before
`apply_patch` edits. The shim runs [`guard.py`](./scripts/guard.py) with the system
`python3` (3.9 or later), which applies two policies:

- [`block_dangerous_git.py`](./scripts/block_dangerous_git.py) allows ordinary
  `git push`. It blocks force pushes (including `--force-with-lease` and `+` refspecs),
  remote deletions, `--mirror`, `--prune`, `send-pack`, `subtree push`, `lfs push`,
  `svn dcommit`, `p4 submit`, `reset --hard`, `clean -f`, force-deleting a branch,
  discarding working-tree changes (`checkout .`, `checkout -f`, `switch -f`, a
  whole-tree `restore` that is not `--staged` only), `stash clear`/`drop`,
  `filter-branch`, `update-ref`, `reflog expire`/`delete`, `worktree remove -f`,
  `--no-verify` and `commit -n`, `SKIP=` or `PRE_COMMIT_ALLOW_NO_CONFIG=` (except the
  documented `SKIP=nextflow-lint src/check.sh`, including shell invocation and
  `--quick`), `pre-commit uninstall`, setting `core.hooksPath`, `include.path`, an alias
  or `clean.requireForce`, and a command whose name is built at run time, such as
  `$GIT push`. Git accepts a prefix of a long option, so `--har` counts as `--hard`.
- [`protect_ci.py`](./scripts/protect_ci.py) denies edits to the paths in
  [`CODEOWNERS`](../CODEOWNERS) and to `.git/hooks`, `.git/config` and `.git/info`, in
  any letter case or spelling (`src/../src/check.sh`, a glob such as `.github/work*`, an
  absolute or symlinked path). A shell command that names one may only read it (`cat`,
  `grep`, `git diff`, ...) or run it (`src/check.sh`,
  `python3 .github/scripts/check_pr_body.py`), without redirecting output into a
  protected path or passing one as an argument. Deleting or overwriting a directory that
  holds protected paths (`.github`, `src`, `.git`, `deployment`, the repository root, a
  parent of it, or `~`) is denied. For commands that may write, `xargs` and `parallel`
  require a direct pipe from a recognized literal path list or a `grep -l` search with
  explicit roots outside protected paths. The hook follows `cd` along the line from the
  payload's `cwd`. PowerShell lines get the same checks, with `Remove-Item`,
  `Set-Content` and similar cmdlets treated as destructive. An `apply_patch` patch, raw
  or in JSON, is checked by every file path it names.

[`shell_words.py`](./scripts/shell_words.py) splits each line into simple commands with
`shlex`, after dropping comments and here-document bodies (so a commit message may say
`git push`) and taking out `$(...)`, backticks and `<(...)` to check as commands of
their own. It looks through wrappers such as `sudo`, `env`, `xargs`, `uv run` and
`find -exec`, and into `bash -c` and `eval`.

The hook is a guardrail against an agent's mistakes, not a sandbox: CODEOWNERS and
branch protection enforce the boundary. Deliberate evasion, such as text piped into a
shell, a patch applied with `git apply` or `patch`, `$'...'` quoting, a Git alias, or a
program Git runs from configuration, is out of scope.

A denial is `{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: ..."}` on
standard output with exit status 0; an allowed request prints nothing. A malformed
payload, unexpected arguments, a missing `python3`, or any error in the script is
denied. To try the policy without running a command:

```bash
printf '%s' '{"toolName":"bash","toolArgs":"{\"command\":\"git push --force\"}"}' \
  | .github/hooks/scripts/agent-guard.sh
```

[`tests/ci/test_agent_hooks.py`](../../tests/ci/test_agent_hooks.py) covers the policy.
Blocked operations must be run by a human outside the agent. Hook files must be on the
default branch before Copilot in the cloud uses them.
