# Git safety hook

[`git-safety.json`](./git-safety.json) registers the same script for two events:
`preToolUse`, which receives `toolName` and `toolArgs`, and the compatible `PreToolUse`
alias on `Bash`, which receives snake_case fields such as `tool_input`. Both call
[`block-dangerous-git.sh`](./scripts/block-dangerous-git.sh) before shell commands
execute, and both use the same response.

Each hook is a bash shim that runs a Python script beside it, and both scripts parse
shell commands with the shared [`shell_words.py`](./scripts/shell_words.py). The script
joins backslash-newline continuations, splits the command into simple commands on
unquoted `;`, `&`, `|` (with `|&` read as one pipe), parentheses and newlines, and reads
each command substitution (`$(...)`, backticks, `<(...)`) as commands of its own with
their own quoting, also inside double quotes and unquoted here-documents, where
substitutions still run. It then finds each `git` in command position: first on its
command, after `time` (with `-p` or `--`) or `coproc` (with an optional name), after a
wrapper such as `sudo`, `env` or `xargs` or a launcher such as `setsid`, `script`, `su`,
`chroot` or `arch`, by a full path, or inside `sh -c` and `eval`, also after shell
options such as `bash -o pipefail -c`, with global options such as `-C`, `-c` and
`--attr-source`. A global option the hook does not know is denied, since it may hide the
subcommand. A quoted separator, as in `git commit -m 'a; b' --no-verify`, does not split
the command, and an argument such as the `git` in `echo git push` is not a Git call. The
hook recognizes redirections even without a space before the operator, so it blocks both
`git reset --hard>/dev/null` and `git>/dev/null push`.

A here-document body is data, so `cat <<'EOF'` or `git commit -F - <<'EOF'` may contain
the text `git push`. If a shell reads the body, as in `bash <<'EOF'`, the hook checks
its lines as commands. The same holds for a here-string, as in `bash <<< 'git push'`,
and for the literal text that `echo`, `printf` or a here-document pipes into a shell, as
in `printf 'git push\n' | bash`, also across a newline after the `|`. When a group,
subshell, loop or conditional is piped into a shell, as in
`{ printf 'git push'; } | bash` or `for i in 1; do echo git push; done | sh`, the hook
does not track where it starts, so it checks everything printed earlier on the line.
When the hook cannot find the end of a here-document, as with the `<<` in `let x=1<<2`,
it checks every line as commands instead. Git accepts any unambiguous prefix of a long
option, so the hook reads `--har` as `--hard` and `--no-verif` as `--no-verify`. A Git
alias already defined in the configuration is checked as the command it runs, looked up
from the directory in the payload's `cwd`. After a `cd` or a `GIT_DIR` assignment on the
line, the alias may belong to another repository, so a name that is not a Git command is
denied. Commands that Git runs for you are checked as commands too: `git rebase --exec`,
`git submodule foreach`, `git bisect run`, `git difftool --extcmd`, `--upload-pack`,
configuration that names a program (such as `core.sshCommand`, `core.fsmonitor`,
`core.pager` or `diff.external`, set in any of the ways listed below for
`core.hooksPath`) and variables such as `GIT_SSH_COMMAND` and `GIT_EDITOR`. So
`git -c core.pager=less log` passes, but `git rebase --exec 'git push' HEAD~1` does not.
It blocks these operations:

- `git push`, including forced pushes, and the other commands that write to a remote:
  `git send-pack`, `git http-push`, `git subtree push`, `git lfs push`,
  `git svn dcommit` and `git p4 submit`.
- `git reset --hard`.
- `git clean` with `-f` or `--force`, in any flag order.
- `git branch` force-deletes: `-D`, or `-d`/`--delete` with `-f`/`--force`.
- `git checkout` of the whole tree and `git checkout -f`.
- `git switch` with `-f`, `--force` or `--discard-changes`.
- `git restore` of the whole tree, unless it updates only the index. Both hooks
  recognize pathspecs such as `.`, `:/`, `*`, `:(top)*` and `:(top,glob)**` for restore
  and checkout. They treat exclusions conservatively because an exclusion by itself
  selects everything else. For example, `git restore -qS .` only unstages changes, while
  `git restore --staged -qW .` also overwrites working files. Both hooks deny checkout
  and working-tree restores with `--pathspec-from-file` because the selected paths come
  from a file or standard input. Index-only restores remain allowed.
- `--no-verify` on any Git command, and `git commit -n`.
- Skipping pre-commit hooks with the `SKIP` or `PRE_COMMIT_ALLOW_NO_CONFIG` environment
  variables, set before the command or with `export`. The one exception is
  `SKIP=nextflow-lint src/check.sh`, which the repository README documents for machines
  without Nextflow.
- Pointing Git at configuration files the hook does not see, with `GIT_CONFIG_GLOBAL`,
  `GIT_CONFIG_SYSTEM`, `GIT_CONFIG`, `HOME` or `XDG_CONFIG_HOME`, set before any command
  or with `export`, since such a file may set `core.hooksPath` or an alias.
- Configuration that can disable or replace Git hooks: `core.hooksPath`, `include.path`
  or `includeIf.<condition>.path`, set with `git -c` (attached or not), `--config-env`,
  `git config` (reading it is allowed), or the `GIT_CONFIG_PARAMETERS` and
  `GIT_CONFIG_KEY_<n>` environment variables.
- Defining a Git alias (`alias.<name>`) in any of those ways, since an alias can run any
  command under another name.
- Git run by `xargs` or `parallel`, whose input may add any argument, unless it names a
  subcommand that stays harmless whatever is added, such as `git add` or `git log`, with
  no `-c` before it.
- `git stash clear` and `git stash drop`.
- `git update-ref`, `git symbolic-ref -d`, `git reflog expire`, `git reflog delete` and
  `git filter-branch`, which delete, move or rewrite branches and history.
- `git worktree remove` with `-f` or `--force`.
- Setting `clean.requireForce`, in any of the ways listed for `core.hooksPath`, since it
  lets `git clean` delete files without `-f`.
- `pre-commit uninstall`, also run through `uv run`, `uvx` or `python -m pre_commit`,
  since a removed hook is skipped as surely as one skipped with `--no-verify`.
- A command whose name is built when the line runs, from a command substitution or a
  variable, as in `$(echo git) push` or `$GIT push`, since it may be Git. A variable
  that only names the directory, as in `"$VIRTUAL_ENV/bin/python"`, is fine.

Normal inspection commands such as `git status`, `git diff`, and `git log`, as well as
non-destructive Git workflows, continue through the agent's normal permission flow. The
hook is a guardrail, not a sandbox: arguments built at run time, such as a variable that
expands to `push`, are not detected. It requires `python3`, Python 3.9 or later; without
it every shell command is denied.
[`tests/ci/test_git_safety_hook.py`](../../tests/ci/test_git_safety_hook.py) covers the
policy.

A blocked command produces
`{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: ..."}` on standard
output with exit status 0; Copilot treats a nonzero exit as a hook error, not a denial.
An allowed command produces no output and exits 0. A malformed payload, unexpected
arguments, or a missing `python3` are denied the same way rather than continuing without
the policy check.

To test the policy without running a blocked command:

```bash
printf '%s' \
  '{"toolName":"bash","toolArgs":"{\"command\":\"git push\"}"}' \
  | .github/hooks/scripts/block-dangerous-git.sh
```

Blocked operations must be run manually outside the agent after reviewing the repository
state. Repository-level hook files must be merged to the default branch before Copilot
in the cloud uses them.

## CI protection hook

[`protect-ci.json`](./protect-ci.json) runs [`protect-ci.sh`](./scripts/protect-ci.sh)
before file edits and shell commands. It denies, with the same JSON response and exit
status 0, any edit to the paths listed in [`CODEOWNERS`](../CODEOWNERS) and to
`.git/hooks`, `.git/config` and `.git/info`: removing a hook skips the checks it runs,
and the repository configuration can point Git at other hooks, such as with
`core.hooksPath`. `git config user.name ...` and other `git config` commands still run,
since they do not name the file. Paths are normalized first, so `.github/./workflows`,
`src/../src/check.sh` and `a//b` count as the paths they name, and a protected directory
counts with or without a trailing slash.

Shell commands are split as the Git safety hook splits them, after backslash-newline
continuations are joined, so a command substitution is checked as a command even inside
double quotes; `bash -c`, `sh -c` and `eval` strings are checked the same way. A command
that names a protected path is allowed only if it reads it (`cat`, `grep`, `ls`,
`git diff` and similar) or runs it (`src/check.sh`, `bash src/check.sh`,
`uv run python .github/scripts/check_pr_body.py`); anything else, including interpreter
code such as `python3 -c`, is denied. Its output may be redirected to an unprotected
file, as in `src/check.sh > /tmp/check.log 2>&1`, but not to a protected path, a glob
that may match one, or a target built when the line runs, such as `> $OUT`. Reader
options that write a file or run a program are denied too: `git --output`, `git -c`,
`xxd` with an output file, `tree -o`, `less -o` and `rg --pre`. A command that deletes,
moves or rewrites `.github`, `src` or `deployment` themselves, or a glob of their
contents, is denied too, as is `pytest --basetemp` aimed at them. The same holds for
`.git`, the repository root and every directory above it, as in `rm -rf .`,
`find . -delete`, `cp x.md .` or `rm -rf ../*`, and for `$PWD`, `$HOME` and `~`. `find`
counts as changing files only with an action such as `-delete` or `-exec`. These checks
use a list of tools that delete, move or overwrite files: `rm`, `mv`, `cp`, `rsync`,
`sed`, `tar` and similar, tools that move files to the Trash (`trash`, `gio`), `rimraf`,
and package runners that can run any tool (`npx`, `npm exec`, `pnpm dlx`, `bunx`). A
deleting tool missing from the list is not caught. A command near protected paths whose
name is built when the line runs, as in `$(echo rm) src/check.sh`, is denied. A glob or
brace pattern that may expand to a protected path, such as `.github/work*`,
`src/chec?.sh` or `AGENTS.{md,txt}`, counts as naming it.

A protected script may take output paths, so the hook also rejects arguments naming
protected paths, including values in `--option=path` form.

Output can also carry such a path to a command that does not name it, as in
`ls -d .github/* | xargs rm -rf` or `rm -rf $(ls -d .github)`. So when a shell line
names a protected path or one of those directories, or pipes on the output of a command
that lists the repository's files (`ls`, `find`, `rg`, `grep` or `fd` with no path or
with the root, `pwd`, and `git ls-files`, `git diff` and similar unless given paths
after `--`), and also has an unquoted pipe or a command substitution, every command on
it that may change files (`xargs`, `rm`, `sed`, `awk` and the others above, except
`tee`, which writes only the files it names) or that runs code from standard input
(`sh`, `python3` with no script) is denied. Run such a command on its own line instead.
A here-document whose body names a protected path or one of those directories is checked
the same way, as input to the command that reads it: `cat > notes.md <<'EOF'` may
mention `rm src/check.sh`, but `bash <<'EOF'`, `python3 - <<'EOF'` or
`git apply <<'EOF'` with such a body is denied.

Paths and command names are matched in any letter case, since the default macOS and
Windows file systems resolve `agents.md` to `AGENTS.md`. The hook follows `cd`, `pushd`
and `Set-Location` along a shell line, so after `cd .github` the operand `workflows`
counts as `.github/workflows`. It starts from the directory in the payload's `cwd`
field, or the repository root when there is none. After a `cd` to a directory it cannot
work out, such as `cd "$DIR"`, every later command on a line that names a protected path
or one of those directories is treated as naming a protected path.

When a conditional may skip a directory change, the hook checks subsequent commands from
both the previous and the new directory. It denies commands with more than 32 possible
working directories.

In Bash, directory changes inside parentheses, command substitutions or a child shell
such as `bash -c` stay local to that shell. For example, after
`cd src && (cd .. && pwd)`, the hook still resolves `check.sh` as `src/check.sh`. A `cd`
run through `eval` changes the current shell's directory.

File edits must supply exactly one nonblank string in `path`, `file_path` or `filePath`.
The hook resolves relative paths from the payload's absolute `cwd`, defaulting to the
repository root. For example, an edit to `check.yml` from the repository's
`.github/workflows` directory is blocked.

The hook treats `\` as `/` in file-editing tools and PowerShell commands. For example,
it denies an `Edit` or `Write` request for `C:\repo\.github\workflows\check.yml`.

Because the hook has no list of destructive cmdlets, once a PowerShell command line
names a protected path or one of those directories, every command in it, piped ones
included, must be a read (`Get-Content`, `Get-ChildItem`, `Select-String`, `git diff`
and similar) or run a protected script. Like the Git safety hook, this is a guardrail:
paths reached through variables or other run-time expansion are not detected. A
malformed payload or a missing `python3` is denied.
[`tests/ci/test_protect_ci_hook.py`](../../tests/ci/test_protect_ci_hook.py) covers the
policy.
