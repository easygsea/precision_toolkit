# Agent hook

[`agent-guard.json`](./agent-guard.json) runs
[`agent-guard.sh`](./scripts/agent-guard.sh) before shell commands, file edits and
`apply_patch` edits, for both the Copilot CLI `preToolUse` and the `PreToolUse` events.
It runs [`guard.py`](./scripts/guard.py) with the system `python3` (3.9+), which applies
two policies:

- [`block_dangerous_git.py`](./scripts/block_dangerous_git.py) allows ordinary
  `git push` but blocks force pushes (including `--force-with-lease` and `+` refspecs),
  remote deletions, `--mirror`, `--prune`, setting `remote.<name>.push` or
  `remote.<name>.mirror` (`-c`, `--config-env`, `GIT_CONFIG_*`, `git config`),
  `remote add --mirror`, `send-pack`, `subtree push`, `lfs push`, `svn dcommit`,
  `p4 submit`, `reset --hard`, `clean -f`, force branch deletion, discarding
  working-tree changes (`checkout .`, `checkout -f`, `switch -f`, whole-tree `restore`
  not limited to `--staged`), `stash clear`/`drop`, `filter-branch`, `update-ref`,
  `reflog expire`/`delete` and `worktree remove -f`. It blocks hook bypasses
  (`--no-verify`, `commit -n`, `SKIP=`, `PRE_COMMIT_ALLOW_NO_CONFIG=`,
  `pre-commit uninstall`, setting `core.hooksPath`, `include.path`, an alias or
  `clean.requireForce`), except `SKIP=nextflow-lint src/check.sh` with or without a
  shell or `--quick`. Run-time command names (`$GIT push`) are blocked, and option
  prefixes count (`--har` is `--hard`).
- [`protect_ci.py`](./scripts/protect_ci.py) denies edits to
  [`CODEOWNERS`](../CODEOWNERS) paths and `.git/hooks`, `.git/config` and `.git/info`,
  however spelled (case, `src/../src/check.sh`, globs like `.github/work*`, absolute or
  symlinked paths). Commands may only read (`cat`, `grep`, `git diff`, ...) or run
  (`src/check.sh`, `python3 .github/scripts/check_pr_body.py`) protected paths, never
  redirect into them or pass them as arguments, or delete or overwrite a directory
  holding them (`.github`, `src`, `.git`, `deployment`, the repository root or a parent,
  `~`). Writing `xargs` and `parallel` need a direct pipe from a literal path list or
  `grep -l` with explicit roots outside protected paths. `cd` is followed from the
  payload's `cwd`. PowerShell gets the same checks (`Remove-Item`, `Set-Content` and
  similar are destructive), and `apply_patch` patches, raw or JSON, are checked by every
  path they name.

[`shell_words.py`](./scripts/shell_words.py) splits lines into simple commands with
`shlex`, skipping comments and here-documents (a commit message may say `git push`),
checking `$(...)`, backticks and `<(...)` separately and looking through `sudo`, `env`,
`xargs`, `uv run`, `find -exec`, `bash -c` and `eval`. The hook catches agent mistakes,
not deliberate evasion (piping text into a shell, `git apply`, `patch`, `$'...'`, Git
aliases or configured programs): CODEOWNERS and branch protection enforce the boundary.

A denial prints
`{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: ..."}` and exits 0;
an allowed request prints nothing. Malformed payloads, unexpected arguments, a missing
`python3` and script errors are denied. To try the policy:

```bash
printf '%s' '{"toolName":"bash","toolArgs":"{\"command\":\"git push --force\"}"}' \
  | .github/hooks/scripts/agent-guard.sh
```

[`tests/ci/test_agent_hooks.py`](../../tests/ci/test_agent_hooks.py) covers the policy.
A human runs blocked operations outside the agent. Copilot in the cloud uses hook files
only from the default branch.
