"""Tests for the Copilot hook that blocks destructive Git commands."""

import importlib.util
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".github/hooks/scripts/block-dangerous-git.sh"
SCRIPT = REPO_ROOT / ".github/hooks/scripts/block_dangerous_git.py"
COPILOT_HOOKS = REPO_ROOT / ".github/hooks/git-safety.json"

pytestmark = pytest.mark.skipif(
    shutil.which("python3") is None, reason="python3 is required by the Git safety hook"
)

BLOCKED = [
    "git push",
    "git  push",
    "git push --force origin main",
    "git -C . push origin feature",
    "git -c core.hooksPath=/dev/null push",
    "sudo /usr/bin/git push",
    "ls && git push",
    "echo $(git push)",
    'bash -c "git push"',
    'bash -lc "git push"',
    "sh -ec 'git push'",
    'bash -cl "git reset --hard"',
    "git \\\npush",
    "git \\\n  push origin main",
    "git reset \\\n--hard",
    "git reset --hard",
    "git reset --hard>/dev/null",
    "git push>>'push log'",
    "git reset --hard</dev/null",
    "git>/dev/null push",
    "git 2> errors push",
    "git reset HEAD~1 --hard",
    "git clean -f",
    "git clean -fd",
    "git clean -xfd",
    "git clean -df",
    "git clean --force",
    "git branch -D old",
    "git branch -Df old",
    "git branch --delete --force old",
    "git branch -d -f old",
    "git checkout .",
    "git checkout -- .",
    "git checkout -f main",
    "git restore .",
    "git restore --pathspec-from-file=paths.txt",
    "git checkout HEAD --pathspec-from-file -",
    "git restore -SW --pathspec-fr=paths.txt",
    "git restore -- ':(top)*'",
    "git checkout HEAD -- ':(top,glob)**'",
    "git restore -- './.'",
    "git restore -- ':/*'",
    "git restore -- ':(exclude)README.md'",
    "git restore --staged -qW .",
    "git restore -S --no-staged .",
    "git restore -- . -S",
    "git restore -sHEADS .",
    "git restore --worktree --staged .",
    "git restore -m .",
    "git checkout -m .",
    "Git push",
    "GIT push",
    "git.exe push",
    "/usr/bin/Git.EXE push",
    "git commit --no-verify -m 'message'",
    "git commit -nm message",
    "git commit -n -m message",
    "git commit -nuno -m message",
    "git merge --no-verify feature",
    "git stash clear",
    "git stash drop",
    "git push 'unbalanced",
    "git commit -m 'hello; world' --no-verify",
    'git commit -m "a | b && c" --no-verify',
    "git commit -m '' --no-verify -m '#7 fix parser'",
    'git commit -m "" -n',
    "git commit -m 'a (b)' -n",
    'echo "$(git push)"',
    'echo "`git push`"',
    "sudo -u root git push",
    "env FOO=1 git push",
    "find . -exec git push \\;",
    "if git push; then true; fi",
    "{ git push; }",
    "2>/dev/null git push",
    "eval 'git push'",
    "git -c core.hooksPath=/dev/null commit -m '#7 fix parser'",
    "git -c CORE.HOOKSPATH commit -m message",
    "git -ccore.hooksPath=/dev/null commit -m message",
    "git --config-env=core.hooksPath=HOOKS commit -m message",
    "git --config-env core.hooksPath=HOOKS commit -m message",
    "git -c include.path=/tmp/hooks.cfg commit -m message",
    "git -c includeIf.onbranch:main.path=/tmp/x commit -m message",
    "git config core.hooksPath /dev/null",
    "git config --global core.hooksPath /tmp/hooks",
    "git config set core.hooksPath /dev/null",
    "git config --unset core.hooksPath",
    "git config core.hooksPath get",
    "git config core.hooksPath list",
    "git config --global core.hooksPath get",
    "git config --file --get core.hooksPath /dev/null",
    "git config -- core.hooksPath --get",
    "GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git commit -m x",
    "export GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/dev/null'\"",
    'echo "$(true; git push)"',
    'echo "x $(echo "a; b"; git push) y"',
    'echo "`true; git push`"',
    "cat <(git push)",
    "(cd sub && git push)",
    'echo "$(date)" && git push',
    "bash <<'EOF'\ngit push\nEOF",
    "sudo bash -s <<EOF\ngit push\nEOF",
    "cat <<EOF\n$(git push)\nEOF",
    "cat <<'EOF' > notes.md\ntext\nEOF\ngit push",
    "cat <<<'text'; git push",
    "let x=1<<2\ngit push",
    "echo ok\t# don't push\ngit push",
    "echo ok;#'\ngit push",
    "echo a\\\t#; git push",
    "git $'push'",
    "$'git' push",
    "git $'\\x70ush'",
    "g$'it' push",
    "echo $'it\\'s'; git push",
    "sudo -u root git push",
    "bash <<< 'git push'",
    "bash<<<'git push'",
    'sudo bash 0<<<"git reset --hard"',
    "printf 'git push\\n' | bash",
    "echo git push | sh",
    "printf 'git %s\\n' push | bash",
    "cat <<< 'git push' | bash",
    "cat <<END | bash\ngit push\nEND",
    "echo git push | cat | sudo -s",
    'bash -o pipefail -c "git push"',
    'bash -o pipefail -c "git reset --hard"',
    "bash -euo pipefail -c 'git push'",
    "bash +O extglob -c 'git push'",
    "bash --rcfile x -c 'git push'",
    "bash -c -- 'git push'",
    "git reset --har HEAD~3",
    "git reset --ha",
    "git commit --no-verif -m '#7 fix x'",
    "git clean --forc",
    "git branch --del --forc old",
    "git -c alias.p=push p",
    "git -c ALIAS.p=push p",
    "git config alias.yolo 'push --force'",
    "git config --global alias.p push",
    "git config set alias.p push",
    "GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push git p",
    "export GIT_CONFIG_PARAMETERS=\"'alias.p'='push'\"",
    "echo push | xargs git",
    "printf 'push --force origin main' | xargs git",
    "cat commands.txt | xargs git",
    "echo --no-verify | xargs git commit -m x",
    "ls | xargs git checkout --",
    "xargs -I{} git {} < commands.txt",
    "xargs git -c core.pager=x add < files.txt",
    "parallel git ::: push",
    "parallel git {} ::: push",
    "git switch --discard-changes main",
    "git switch --discard main",
    "git switch -f main",
    "git switch --force main",
    "git checkout-index -fa",
    "git checkout-index -a -f",
    "git checkout-index --all --force",
    "git ls-files | git checkout-index -f --stdin",
    "git read-tree --reset -u HEAD",
    "git read-tree -u --reset HEAD",
    "SKIP=semgrep,ruff-check git commit -m '#7 fix x'",
    "env SKIP=semgrep git commit -m x",
    "export SKIP=semgrep; git commit -m x",
    "PRE_COMMIT_ALLOW_NO_CONFIG=1 git commit -m x",
    "SKIP=semgrep src/check.sh",
    "SKIP=nextflow-lint git commit -m x",
    "export SKIP=nextflow-lint; src/check.sh",
    "setsid git push origin main",
    "script -q /dev/null git push",
    "arch -arm64 git push",
    "su -c 'git push' someone",
    "chroot / git push",
    "git rebase --exec 'git push origin HEAD' HEAD~1",
    "git rebase --exec='git push' HEAD~1",
    "git rebase -ix 'git push' HEAD~1",
    "git rebase -x'git push' HEAD~1",
    "git submodule foreach 'git push'",
    "git submodule --quiet foreach --recursive git push",
    "git bisect run git push",
    "git bisect run sh -c 'git push'",
    "git difftool --extcmd 'git push'",
    "git fetch --upload-pack='git push' origin",
    "git clone -c core.sshCommand='git push' url",
    "git filter-branch --tree-filter true HEAD",
    "git -c core.sshCommand='git push' fetch",
    "git -c core.fsmonitor='git push' status",
    "git -c diff.external='git push' diff",
    "git --config-env=core.sshCommand=CMD fetch",
    "git config core.pager 'git push'",
    "git config --global core.sshCommand 'git push'",
    "GIT_SSH_COMMAND='git push' git fetch",
    "export GIT_EDITOR='git push'",
    "GIT_CONFIG_KEY_0=core.sshCommand GIT_CONFIG_VALUE_0=x git fetch",
    "git --attr-source HEAD push origin main",
    "git --unknown-option push",
    "GIT_CONFIG_GLOBAL=/tmp/g git commit -m x",
    "GIT_CONFIG_SYSTEM=/tmp/g git commit -m x",
    "HOME=/tmp/x git commit -m x",
    "export XDG_CONFIG_HOME=/tmp/x; git commit -m x",
    "cd ../other && git unknown-alias",
    "GIT_DIR=../other/.git git unknown-alias",
    "$(echo git) push origin main",
    "`echo git` push",
    "X=git; $X push",
    '"$GIT" push',
    "sudo g$(echo it) push",
    "sudo $(echo git) push",
    "git update-ref -d refs/heads/main",
    "git update-ref refs/heads/main HEAD~3",
    "git update-ref --stdin < refs.txt",
    "git symbolic-ref -d HEAD",
    "git reflog expire --expire=now --all",
    "git reflog delete HEAD@{1}",
    "git worktree remove --force ../wt",
    "git worktree remove -f ../wt",
    "git -c clean.requireForce=false clean -dx",
    "git -cclean.requireForce=false clean -d",
    "git config clean.requireForce false",
    "git config --global clean.requireForce false",
    "GIT_CONFIG_KEY_0=clean.requireForce GIT_CONFIG_VALUE_0=false git clean -dx",
    "export GIT_CONFIG_PARAMETERS=\"'clean.requireForce'='false'\"",
    "pre-commit uninstall",
    "pre-commit uninstall -t commit-msg",
    "uv run pre-commit uninstall && git commit -m '#7 fix x'",
    "uvx pre-commit uninstall",
    "python3 -m pre_commit uninstall",
    "printf 'git push' |& bash",
    "{ printf 'git push'; } | bash",
    "{ printf 'git push'; } 2>&1 | bash",
    "(echo git push) | bash",
    "for i in 1; do echo git push; done | bash",
    "if true; then echo git push; fi | sh",
    "printf 'git push' |\nbash",
    "{ printf 'git push' | cat; } | bash",
    "time -p git push",
    "time -- git push",
    "coproc git push",
    "coproc pusher { git push; }",
    "git send-pack origin HEAD:refs/heads/main",
    "git http-push https://example.com/repo.git main",
    "git subtree push --prefix=docs origin main",
    "git subtree -P docs push origin main",
    "git lfs push origin main",
    "git svn dcommit",
    "git p4 submit",
    "uv run python -m pre_commit uninstall",
]

ALLOWED = [
    "git checkout-index -a",
    "git checkout-index -f README.md",
    "git read-tree -m -u HEAD main",
    "git read-tree --reset HEAD",
    "git status>/dev/null",
    "git reset '--hard>notes'",
    r"git reset --hard\>notes",
    "git status\t# then git push",
    "echo '#'; git status",
    "echo \\#; git status",
    "echo $'git push'",
    "git status --short",
    "git log --oneline -5",
    "git diff -- .",
    "git add .",
    "git clean -d",
    "git reset --soft HEAD~1",
    "git branch -d merged",
    "git branch -f topic HEAD",
    "git checkout main",
    "git checkout .github/hooks/README.md",
    "git restore --staged .",
    "git restore --staged --pathspec-from-file=paths.txt",
    "git restore -- --pathspec-from-file=literal",
    "git restore --staged -- ':(top)*'",
    "git restore -- ':(top)docs/README.md'",
    "git restore -qS .",
    "git restore -W --no-worktree -S .",
    "git restore -m src/precision_toolkit/__init__.py",
    "git restore src/check.sh",
    "git commit -m 'fix -n handling'",
    "git commit -am 'update docs'",
    "git commit -uno -m '#7 fix parser'",
    "git commit -Snokey -m '#7 fix parser'",
    "git commit -m 'it'\\''s fine'",
    "git stash pop",
    "git",
    "uv run pytest -q",
    "rg -n 'git push' docs",
    "echo git push",
    "printf '%s\\n' git reset --hard",
    "grep -rn 'git clean -f' .",
    "echo 'a; git push'",
    "git commit -m 'never; git push'",
    "cat <<'EOF'\ngit push\nEOF",
    "cat <<-EOF > notes.md\n\tgit push --no-verify\n\tEOF",
    "git commit -F - <<'EOF'\n#7 never git push; git reset --hard\nEOF",
    "cat <<'A' <<'B'\ngit push\nA\ngit reset --hard\nB",
    "git config core.hooksPath",
    "git config --get core.hooksPath",
    "git config get core.hooksPath",
    "git config --file .git/config --get core.hooksPath",
    "git -c user.name=someone commit -m message",
    'echo "$(git status)"',
    'echo "a ) ; git push"',
    'echo "$(date) git push"',
    'git log --format="%h $(echo x)"',
    'bash -o pipefail -c "git status"',
    "echo git push | grep push",
    "printf '%s\\n' git reset --hard",
    "cat <<<'git push'",
    "bash -o pipefail script.sh",
    "echo hello | bash",
    "printf 'git push' > notes.txt; bash script.sh",
    "git commit -m 'SKIP=semgrep is documented'",
    "git commit --message=--no-verify",
    "echo SKIP=semgrep",
    "SKIP= git commit -m x",
    "SKIP=nextflow-lint src/check.sh",
    "git -c core.pager=less log -1",
    "git --no-pager log -1",
    "git --attr-source=HEAD log -1",
    "git --version",
    "git rebase -i HEAD~3",
    "git rebase -X theirs main",
    "git rebase --exec 'uv run pytest' HEAD~3",
    "git submodule foreach git status",
    "git bisect run uv run pytest",
    "cd sub && git status",
    "git ls-files -z | xargs -0 git add",
    "git diff --name-only | xargs git log --oneline --",
    "git switch main",
    "git switch -c feature",
    "git config alias.st",
    "git config --get alias.st",
    "git branch --delete merged",
    "pre-commit install",
    "uv run pre-commit run --all-files",
    "xargs echo $(date)",
    '"$VIRTUAL_ENV/bin/python" -m pytest',
    "uv run pytest --basetemp=$(mktemp -d)",
    "git config --get clean.requireForce",
    "git worktree remove ../wt",
    "git reflog",
    "{ echo hi; } | cat",
    "(echo git push) | cat",
    "time -p git status",
    "coproc git status",
    "git subtree split --prefix=docs",
    "git lfs ls-files",
    "git status |& head",
    "git reflog show main",
]


def run_hook(
    payload: str, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the hook with ``payload`` on stdin and ``args`` on its command line."""
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(HOOK), *args],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def copilot_payload(command: str) -> str:
    """Build a Copilot CLI style ``toolArgs`` payload."""
    return json.dumps(
        {"toolName": "bash", "toolArgs": json.dumps({"command": command})}
    )


def snake_case_payload(command: str) -> str:
    """Build a ``PreToolUse`` alias style ``tool_input`` payload."""
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def copilot_decision(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """Check the Copilot denial contract and return the decoded decision."""
    assert result.returncode == 0, result
    assert result.stdout.endswith("\n")
    decision = json.loads(result.stdout)
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"].startswith("BLOCKED:")
    return decision


def assert_copilot_allowed(result: subprocess.CompletedProcess[str]) -> None:
    """Check that Copilot continues with no decision and no hook error."""
    assert result.returncode == 0, result
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.parametrize("command", BLOCKED)
def test_copilot_denies_destructive_commands_with_json(command: str) -> None:
    """Deny destructive Git commands however they are spelled or wrapped."""
    decision = copilot_decision(run_hook(copilot_payload(command)))

    assert command in decision["permissionDecisionReason"]


@pytest.mark.parametrize("command", ALLOWED)
def test_copilot_allows_safe_commands(command: str) -> None:
    """Let inspection and non-destructive Git commands through."""
    assert_copilot_allowed(run_hook(copilot_payload(command)))


@pytest.mark.parametrize("command", BLOCKED)
def test_snake_case_payloads_are_denied_with_json(command: str) -> None:
    """Apply the policy and the JSON denial to ``PreToolUse`` alias payloads."""
    decision = copilot_decision(run_hook(snake_case_payload(command)))

    assert command in decision["permissionDecisionReason"]


@pytest.mark.parametrize("command", ALLOWED)
def test_snake_case_payloads_allow_safe_commands(command: str) -> None:
    """Emit no decision for allowed commands in ``PreToolUse`` alias payloads."""
    assert_copilot_allowed(run_hook(snake_case_payload(command)))


BLOCKED_POWERSHELL = [
    "Git push",
    "git.exe push",
    "GIT.EXE push origin main",
    "& 'C:\\Program Files\\Git\\cmd\\git.exe' push",
    "C:\\Git\\bin\\Git.exe push",
    "g`it push",
    "git restore -m .",
]


def powershell_payload(command: str) -> str:
    """Build a Copilot CLI style PowerShell payload."""
    return json.dumps(
        {"toolName": "powershell", "toolArgs": json.dumps({"command": command})}
    )


@pytest.mark.parametrize("command", BLOCKED_POWERSHELL)
def test_powershell_git_spellings_are_denied(command: str) -> None:
    """PowerShell spellings of a Git executable are still checked."""
    copilot_decision(run_hook(powershell_payload(command)))


@pytest.mark.parametrize("command", ["git status", "Git.exe log --oneline -5"])
def test_powershell_safe_git_commands_are_allowed(command: str) -> None:
    """Safe Git commands run from PowerShell are allowed."""
    assert_copilot_allowed(run_hook(powershell_payload(command)))


ALIASES = """[alias]
\tyolo = push --force
\tnested = yolo
\tshout = !git push
\tst = status
\tstatus = push
"""


@pytest.mark.parametrize(
    ("command", "blocked"),
    [
        ("git yolo origin main", True),
        ("git nested", True),
        ("git shout", True),
        ("git st --short", False),
        ("git status", False),
    ],
)
def test_existing_aliases_are_expanded(
    tmp_path: Path, command: str, blocked: bool
) -> None:
    """A Git alias is checked as the command it runs; built-ins shadow aliases."""
    config = tmp_path / "gitconfig"
    config.write_text(ALIASES, encoding="utf-8")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(config)}
    result = run_hook(copilot_payload(command), env=env)
    if blocked:
        copilot_decision(result)
    else:
        assert_copilot_allowed(result)


def test_aliases_are_looked_up_where_the_command_runs(tmp_path: Path) -> None:
    """An alias defined only in the payload's working directory is expanded."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "alias.p", "!git push"], check=True
    )
    payload = json.dumps(
        {
            "toolName": "bash",
            "cwd": str(tmp_path),
            "toolArgs": json.dumps({"command": "git p"}),
        }
    )
    copilot_decision(run_hook(payload))


def load_hook() -> ModuleType:
    """Import the hook script as a module whose globals tests can patch."""
    spec = importlib.util.spec_from_file_location("block_dangerous_git", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_git_budget_fits_the_hook_timeout() -> None:
    """The shared Git budget leaves the hook time to answer before the host stops it."""
    budget = load_hook().GIT_SECONDS
    for entries in json.loads(COPILOT_HOOKS.read_text())["hooks"].values():
        for entry in entries:
            assert budget <= entry["timeoutSec"] - 2


def test_slow_git_is_denied_once_the_budget_is_spent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alias lookups share one budget, so a slow Git ends in a denial in time."""
    fake = tmp_path / "git"
    fake.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    hook = load_hook()
    start = time.monotonic()
    monkeypatch.setattr(hook, "GIT_DEADLINE", start + 0.5)

    with pytest.raises(hook.Blocked, match="did not answer in time"):
        hook.check_command("git one && git two && git three && git four")
    assert time.monotonic() - start < 2


def test_copilot_reason_escapes_quotes_and_newlines() -> None:
    """Keep the JSON valid when the command contains quotes and newlines."""
    command = 'echo "a\\b"\ngit push'
    decision = copilot_decision(run_hook(copilot_payload(command)))

    assert command in decision["permissionDecisionReason"]


MALFORMED = [
    "",
    "not json",
    '{"toolName": "bash"}',
    '{"toolName": "bash", "toolArgs": "not json"}',
    '{"tool_input": "git status"}',
]


@pytest.mark.parametrize("payload", MALFORMED)
def test_copilot_denies_malformed_payloads(payload: str) -> None:
    """Fail closed with a JSON denial when the command cannot be read."""
    decision = copilot_decision(run_hook(payload))

    assert "invalid shell-command payload" in decision["permissionDecisionReason"]


def test_copilot_denies_unexpected_arguments() -> None:
    """Fail closed when the registration passes arguments the script does not take."""
    copilot_decision(run_hook(copilot_payload("git status"), "--vscode"))


def test_copilot_denies_without_python(tmp_path: Path) -> None:
    """Emit a valid JSON denial even when ``python3`` is not on ``PATH``."""
    (tmp_path / "cat").symlink_to(shutil.which("cat") or "/bin/cat")

    result = run_hook(copilot_payload("git status"), env={"PATH": str(tmp_path)})

    copilot_decision(result)


def test_denies_without_the_python_script(tmp_path: Path) -> None:
    """Fail closed when the Python script is not beside the shim."""
    hook = tmp_path / HOOK.name
    shutil.copy(HOOK, hook)
    result = subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(hook)],
        input=copilot_payload("git status"),
        capture_output=True,
        text=True,
        check=False,
    )
    copilot_decision(result)


def hook_commands(entries: list[dict[str, str]], matcher: str) -> list[str]:
    """Return the ``bash`` commands registered for ``matcher``."""
    return [entry["bash"] for entry in entries if entry["matcher"] == matcher]


def test_registrations_run_the_hook_without_arguments() -> None:
    """Register ``preToolUse`` and ``PreToolUse`` with the same bare command."""
    hooks = json.loads(COPILOT_HOOKS.read_text(encoding="utf-8"))["hooks"]
    command = f"./scripts/{HOOK.name}"

    assert sorted(hooks) == ["PreToolUse", "preToolUse"]
    assert hook_commands(hooks["preToolUse"], "bash|powershell") == [command]
    assert hook_commands(hooks["PreToolUse"], "Bash") == [command]
