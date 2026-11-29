# Git safety hook

[`git-safety.json`](./git-safety.json) registers a `preToolUse` hook for Copilot CLI and
Copilot in the cloud, plus the VS Code-compatible `PreToolUse` event.
[`.claude/settings.json`](../../.claude/settings.json) registers the same script as a
Claude Code `PreToolUse` hook on `Bash`. Both call
[`block-dangerous-git.sh`](./scripts/block-dangerous-git.sh) before shell commands
execute.

The script splits the command into tokens, finds each `git` invocation (after `&&`, `;`,
`|`, `$(...)`, `sudo`, a full path, global options such as `-C` and `-c`, or inside
`sh -c` and `eval`), and blocks these operations:

- `git push`, including forced pushes.
- `git reset --hard`.
- `git clean` with `-f` or `--force`, in any flag order.
- `git branch` force-deletes: `-D`, or `-d`/`--delete` with `-f`/`--force`.
- `git checkout` of `.`, `:/` or `*`, and `git checkout -f`.
- `git restore` of `.`, `:/` or `*`, unless it only unstages (`--staged`).
- `--no-verify` on any Git command, and `git commit -n`.
- `git stash clear` and `git stash drop`.

Normal inspection commands such as `git status`, `git diff`, and `git log`, as well as
non-destructive Git workflows, continue through the agent's normal permission flow. The
hook is a guardrail, not a sandbox: commands built at run time, such as variables that
expand to `git push`, are not detected. It requires `jq`; without it every shell command
is denied. [`tests/ci/test_git_safety_hook.py`](../../tests/ci/test_git_safety_hook.py)
covers the policy.

To test the policy without running a blocked command:

```bash
printf '%s' \
  '{"toolName":"bash","toolArgs":"{\"command\":\"git status --short\"}"}' \
  | .github/hooks/scripts/block-dangerous-git.sh

printf '%s' \
  '{"toolName":"bash","toolArgs":"{\"command\":\"git push\"}"}' \
  | .github/hooks/scripts/block-dangerous-git.sh
```

The first command exits successfully. The second writes a block reason to standard error
and exits with status 2, which denies the tool call. A malformed payload is denied the
same way rather than continuing without the policy check.

Blocked operations must be run manually outside the agent after reviewing the repository
state. Repository-level hook files must be merged to the default branch before Copilot
in the cloud uses them.
