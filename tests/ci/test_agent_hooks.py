"""Tests for the agent hook that blocks destructive Git commands and CI edits."""

import ast
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOKS = REPO_ROOT / ".github/hooks"
HOOK = HOOKS / "scripts/agent-guard.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("python3") is None, reason="python3 is required by the hook"
)

GIT_BLOCKED = [
    "git push -uf origin feature",
    "git push --force-with-lease=refs/heads/feature:abc",
    "git push --mir origin",
    "git push --prune origin",
    "git push --delete origin feature",
    "git push -d origin feature",
    "git push origin :refs/heads/feature",
    "git push origin +HEAD:feature",
    "git push --no-verify",
    "git push --force",
    "git -C . push --force origin feature",
    "sudo -u root /usr/bin/git push --force",
    "ls && git push --force",
    'echo "$(git push --force)"',
    "echo `git push --force`",
    "cat <(git push --force)",
    "if git push --force; then true; fi",
    "{ git push --force; }",
    "2>/dev/null git push --force",
    "git>/dev/null push --force",
    "git \\\n  push --force origin main",
    "echo ok \x23 no push\ngit push --force",
    'bash -o pipefail -c "git push --force"',
    "bash -euo pipefail -c 'git reset --hard'",
    "eval 'git push --force'",
    "find . -exec git push --force \\;",
    "Git.exe push --force",
    "git subtree push --prefix=docs origin main",
    "git send-pack origin HEAD:refs/heads/main",
    "git reset --hard",
    "git reset --har HEAD~3",
    "git clean -xfd",
    "git branch -D old",
    "git branch --delete --force old",
    "git checkout .",
    "git checkout -f main",
    "git switch --discard-changes main",
    "git restore .",
    "git restore -- ':(top)*'",
    "git restore --staged -qW .",
    "git restore --pathspec-from-file=paths.txt",
    "git checkout-index --all --force",
    "git read-tree --reset -u HEAD",
    "git commit -m 'a; b' --no-verify",
    "git commit -nm message",
    "git merge --no-verif feature",
    "git stash drop",
    "git filter-branch --tree-filter true HEAD",
    "git update-ref -d refs/heads/main",
    "git reflog expire --expire=now --all",
    "git worktree remove --force ../wt",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -ccore.hooksPath=/dev/null commit -m x",
    "git config --global core.hooksPath /tmp/hooks",
    "git config alias.p push",
    "git -c clean.requireForce=false clean -dx",
    "git -c remote.origin.push=+HEAD:refs/heads/main push origin",
    "git -c remote.origin.mirror=true push origin",
    "git -cremote.origin.mirror=true push origin",
    "git --config-env=remote.origin.push=REFSPEC push origin",
    "git --config-env remote.origin.mirror=MIRROR push origin",
    "GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=:main git push",
    "GIT_CONFIG_PARAMETERS=\"'remote.origin.mirror'='true'\" git push",
    "git config remote.origin.push +HEAD:refs/heads/main",
    "git config --add remote.origin.mirror true",
    "git remote add --mirror=push backup https://example.com/repo.git",
    "GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git commit -m x",
    "SKIP=semgrep git commit -m x",
    "export SKIP=nextflow-lint; src/check.sh",
    "SKIP=nextflow-lint bash -c 'git commit -m x' src/check.sh",
    "SKIP=nextflow-lint bash -o pipefail src/check.sh",
    "SKIP=nextflow-lint bash other.sh src/check.sh",
    "SKIP=nextflow-lint bash -s src/check.sh",
    "pre-commit uninstall",
    "uv run python -m pre_commit uninstall",
    "$(echo git) push",
]

GIT_ALLOWED = [
    "git push",
    "git -C . push -u origin HEAD:feature",
    "git status && git push origin feature",
    "git push --follow-tags origin HEAD",
    "git config --get remote.origin.push",
    "git remote add upstream https://example.com/repo.git",
    "git status --short && git log --oneline -5",
    "git diff -- .",
    "git add .",
    "git clean -d",
    "git reset --soft HEAD~1",
    "git branch -d merged",
    "git checkout main",
    "git checkout docs/README.md",
    "git restore --staged .",
    "git restore -qS .",
    "git restore README.md",
    "git commit -m 'fix -n handling'",
    "git commit -uno -m '#7 fix parser'",
    "git commit --message=--no-verify",
    "git commit -m 'never; git push'",
    "git commit -F - <<'EOF'\n#7 never git push; git reset --hard\nEOF",
    "cat <<-EOF > notes.md\n\tgit push --no-verify\n\tEOF",
    "git status\t# then git push",
    "echo '#'; git status",
    "echo git push | grep push",
    "rg -n 'git push' docs",
    "git config --get core.hooksPath",
    "git config alias.st",
    "git -c user.name=someone commit -m message",
    "git rebase -i HEAD~3",
    "git worktree remove ../wt",
    "SKIP=nextflow-lint src/check.sh",
    "SKIP=nextflow-lint bash src/check.sh",
    "SKIP=nextflow-lint bash src/check.sh --quick",
    "SKIP=nextflow-lint bash -eu -- src/check.sh --quick",
    "SKIP=nextflow-lint uv run bash ./src/check.sh 2>&1 | tail",
    "pre-commit install && uv run pre-commit run --all-files",
    '"$VIRTUAL_ENV/bin/python" -m pytest',
    'echo "$(date) git push"',
    "git",
]

PROTECTED = [
    ".github/workflows/check.yml",
    ".github/hooks/scripts/agent-guard.sh",
    ".github/scripts/check_pr_body.py",
    ".git/config",
    ".git/info/exclude",
    "src/check.sh",
    "agents.md",
    ".GitHub/workflows/check.yml",
    ".github/./workflows/check.yml",
    ".github//workflows/check.yml",
    "src/../src/check.sh",
    "/repo/.github/hooks/../workflows/check.yml",
    r"C:\repo\.github\workflows\check.yml",
    ".pre-commit",
]

UNPROTECTED = [
    r"C:\repo\docs\README.md",
    "src/precision_toolkit/__init__.py",
    "README.md",
    "src/checks.sh",
    ".github/workflows_old/check.yml",
]

CI_DENIED = [
    "rm src/check.sh",
    "sed -i s/a/b/ .github/workflows/check.yml",
    "echo x > src/check.sh",
    "cat x 2>> AGENTS.md",
    "rm -rf .github",
    "rm -rf src/",
    "rm -rf .",
    "rm -rf ../*",
    "rm -rf *",
    "rm -rf .github/work*",
    "cp x.sh src/chec?.sh",
    "touch AGENTS.{md,txt}",
    "find . -delete",
    "sudo rm .git/hooks/pre-commit",
    "git checkout -- .github/workflows/check.yml",
    "git restore .",
    "git diff --output=src/check.sh",
    "python3 -c 'print(1)' src/check.sh",
    "python3 .github/scripts/check_summary.py junit x.xml --summary=src/check.sh",
    "uv run pytest --basetemp=src",
    "cd src && rm check.sh",
    "cd .github && rm -rf workflows",
    "bash -c 'rm -rf .github'",
    "eval 'cd src' && rm check.sh",
    "ls -d .github/* | xargs rm -rf",
    "X=rm; $X -rf .github",
    "sort -o .github/workflows/check.yml .github/workflows/check.yml",
    "sort -uo AGENTS.md AGENTS.md",
    "sort -oAGENTS.md README.md",
    "sort -uosrc/check.sh README.md",
    "cd src && sort -ocheck.sh ../README.md",
    "sort --output=src/check.sh x",
    "uniq x .github/workflows/check.yml",
    "tree -o AGENTS.md",
    "grep -rl foo . | xargs sed -i s/foo/bar/g",
    "git ls-files | xargs sed -i s/a/b/",
    "find . -name '*.yml' | xargs rm",
    "cat README.md | xargs rm",
    "grep foo README.md | xargs rm",
    "grep -rl README.md | xargs rm",
    "echo $FILES | xargs rm",
    "cat README.md | sort | xargs rm",
    "echo build/a.txt; cat README.md | parallel rm",
    "cat README.md |& xargs rm",
    "echo build/a.txt | xargs rm < README.md",
    "echo build/a.txt | xargs -a README.md rm",
    "cat README.md | xargs echo | xargs rm",
    "cat <<< x\nrm -rf .github/workflows\nx",
    "git --namespace x rm -r .github",
    "git --attr-source HEAD rm -r .github",
]

CI_ALLOWED = [
    "cat src/check.sh 2>&1 | head",
    "sudo -u root cat .git/config",
    "git config user.name someone",
    "ls .github/hooks && grep -rn pytest .github",
    "rg -n 'rm -rf .github' docs",
    "git diff -- src/check.sh",
    "git restore --staged src/check.sh",
    "git add .",
    "src/check.sh",
    "./src/check.sh > /tmp/check.log 2>&1",
    "SKIP=nextflow-lint src/check.sh 2>&1 | tail -30",
    "uv sync --locked --group dev && bash src/check.sh",
    "uv run python .github/scripts/check_pr_body.py body.md",
    "cd src && ./check.sh",
    "bash -c 'cd src && pwd'; touch check.sh",
    "rm -rf build && grep -E 'a|b' src/check.sh",
    "rm -rf src/precision_toolkit/__pycache__ build/* ../other-repo/build",
    "rm -f *.pyc",
    "cat src/chec?.sh && ls .git*",
    "find . -name '*.pyc' -print",
    "cat > docs/notes.md <<'EOF'\nNever run rm src/check.sh or rm -rf .github.\nEOF",
    'cd "$(mktemp -d)" && rm -rf out',
    "git diff --name-only -- docs | xargs cat",
    "ls .github/hooks | xargs cat",
    "git apply /tmp/p.diff",
    "git apply --check /tmp/p.diff",
    "patch --dry-run -p1 < /tmp/p.diff",
    "sort src/check.sh | uniq -c",
    "uniq AGENTS.md",
    "uniq -f 1 AGENTS.md",
    "sort -obuild/result.txt README.md",
    "tree .github",
    "grep -rl foo src/precision_toolkit | xargs sed -i s/foo/bar/g",
    "echo build/a.txt | xargs rm",
    "git status; echo build/a.txt | xargs rm",
    "mkdir build/parallel",
    "cat AGENTS.md && echo build/a.txt | xargs rm",
    "git status || echo build/a.txt | xargs rm",
    "git status\necho build/a.txt | xargs rm",
    "echo build/a.txt |\n xargs rm",
    "cat <<< x\necho ok",
]

POWERSHELL_DENIED = [
    "Remove-Item -Recurse -Force .github\\workflows",
    "ri src\\check.sh",
    "Set-Location src; Remove-Item check.sh",
    "Get-Content x.txt > src/check.sh",
    "Set-Content src/che`ck.sh ''",
    "Remove-Item -Recurse ..",
    "pwsh -c 'Remove-Item -Recurse .github'",
]

POWERSHELL_ALLOWED = [
    "get-content .github\\workflows\\check.yml",
    "Get-ChildItem .github -Recurse | Select-String pytest",
    "git diff -- src/check.sh",
    ".\\src\\check.sh",
    "Remove-Item -Recurse build",
]


def run_hook(
    payload: str, *args: str, env: dict[str, str] | None = None, hook: Path = HOOK
) -> subprocess.CompletedProcess[str]:
    """Run the hook shim with ``payload`` on stdin."""
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(hook), *args],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def copilot(tool: str, **args: object) -> str:
    """Build a Copilot CLI payload, whose arguments are a JSON string."""
    return json.dumps({"toolName": tool, "toolArgs": json.dumps(args)})


def claude(tool: str, cwd: Path = REPO_ROOT, **args: object) -> str:
    """Build a ``PreToolUse`` payload, with snake_case fields."""
    return json.dumps({"tool_name": tool, "tool_input": args, "cwd": str(cwd)})


def denied(result: subprocess.CompletedProcess[str]) -> str:
    """Check the denial contract, JSON on stdout and exit 0, and return the reason."""
    assert result.returncode == 0, result
    decision = json.loads(result.stdout)
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"].startswith("BLOCKED:")
    return decision["permissionDecisionReason"]


def allowed(result: subprocess.CompletedProcess[str]) -> None:
    """Check that the hook lets the request through: no output and exit 0."""
    assert (result.returncode, result.stdout) == (0, ""), result


def expect(result: subprocess.CompletedProcess[str], blocked: bool) -> None:
    """Check that the hook denied the request if ``blocked``, else allowed it."""
    denied(result) if blocked else allowed(result)


def codeowned_paths() -> list[str]:
    """Return a file path under each CODEOWNERS entry."""
    lines = (REPO_ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines()
    entries = [line.split()[0].lstrip("/") for line in lines if line.strip()]
    return [f"{e}file" if e.endswith("/") else e for e in entries]


def cases(blocked: list[str], allowed: list[str]) -> list[tuple[str, bool]]:
    """Pair each case with whether the hook must deny it."""
    return [(case, True) for case in blocked] + [(case, False) for case in allowed]


@pytest.mark.parametrize(("command", "blocked"), cases(GIT_BLOCKED, GIT_ALLOWED))
@pytest.mark.parametrize("payload", [copilot, claude])
def test_git_commands(payload: Callable[..., str], command: str, blocked: bool) -> None:
    """Deny force pushes, discarded work and skipped hooks, in both payload formats.

    Reads, ordinary commits and data that mentions Git pass.
    """
    tool = "bash" if payload is copilot else "Bash"
    expect(run_hook(payload(tool, command=command)), blocked)


def test_git_denial_quotes_the_command_as_valid_json() -> None:
    """Keep the JSON valid when the command contains quotes and newlines."""
    command = 'echo "a\\b"\ngit push -f'
    assert command in denied(run_hook(copilot("bash", command=command)))


@pytest.mark.parametrize(
    ("path", "blocked"), cases(PROTECTED + codeowned_paths(), UNPROTECTED)
)
def test_edits(path: str, blocked: bool) -> None:
    """Deny edits to protected paths, the CODEOWNERS entries, in any spelling."""
    expect(run_hook(copilot("edit", path=path)), blocked)
    expect(run_hook(claude("Write", file_path=path)), blocked)


@pytest.mark.parametrize(
    ("tool", "command", "blocked"),
    [("Bash", *case) for case in cases(CI_DENIED, CI_ALLOWED)]
    + [("powershell", *case) for case in cases(POWERSHELL_DENIED, POWERSHELL_ALLOWED)]
    + [("powershell", "C:\\bin\\g`it push -f", True)],
)
def test_shell_commands_near_ci(tool: str, command: str, blocked: bool) -> None:
    """Deny writes and deletions aimed at protected paths or their parents.

    Commands that only read or run protected paths pass. PowerShell paths may use
    backslashes and backtick escapes.
    """
    expect(run_hook(claude(tool, command=command)), blocked)


@pytest.mark.parametrize(
    ("tool", "cwd", "args", "blocked"),
    [
        ("Edit", ".github/workflows", {"file_path": "check.yml"}, True),
        ("Edit", "docs", {"path": "../.github/workflows/check.yml"}, True),
        ("Edit", "docs", {"file_path": "check.yml"}, False),
        ("Edit", ".", {}, True),
        ("Edit", ".", {"path": " "}, True),
        ("Edit", ".", {"path": 123}, True),
        ("Bash", "src", {"command": "rm check.sh"}, True),
        ("Bash", "src", {"command": "echo x > check.sh"}, True),
        ("Bash", ".github", {"command": "rm -rf workflows"}, True),
        ("Bash", "docs", {"command": "rm -rf .."}, True),
        ("Bash", "docs", {"command": "rm -rf ."}, False),
        ("Bash", "src/precision_toolkit", {"command": "rm -rf __pycache__"}, False),
    ],
)
def test_paths_resolve_from_the_request_directory(
    tool: str, cwd: str, args: dict, blocked: bool
) -> None:
    """Resolve paths from the payload's ``cwd`` and reject missing or invalid paths."""
    expect(run_hook(claude(tool, REPO_ROOT / cwd, **args)), blocked)


@pytest.mark.parametrize("command", ["rm -rf LINK", "rm -rf LINK/", "rm -rf ~"])
def test_links_to_the_checkout_and_home_are_protected(
    command: str, tmp_path: Path
) -> None:
    """Treat a link to the checkout, and the home directory, as holding CI files."""
    (tmp_path / "link").symlink_to(REPO_ROOT, target_is_directory=True)
    command = command.replace("LINK", str(tmp_path / "link"))
    denied(run_hook(claude("Bash", command=command)))


@pytest.mark.parametrize(
    ("tool", "args", "blocked"),
    [
        ("view", {"path": ".github/workflows/check.yml"}, False),
        ("Read", {"file_path": "AGENTS.md"}, False),
        ("Grep", {"pattern": "push", "path": ".github"}, False),
        ("glob", {"pattern": "**/*.yml"}, False),
        ("web_fetch", {"url": "https://example.com"}, False),
        ("str_replace_editor", {"path": "src/check.sh"}, True),
        ("str_replace_editor", {"command": "view", "path": "src/check.sh"}, False),
        (
            "str_replace_editor",
            {"command": "str_replace", "path": "src/check.sh"},
            True,
        ),
        ("str_replace_editor", {"command": "create", "path": "notes.md"}, False),
        ("create", {}, True),
    ],
)
def test_non_edit_tools_are_checked_only_by_path(
    tool: str, args: dict, blocked: bool
) -> None:
    """Allow reads and tools without a path, even if a client ignores the matcher."""
    expect(run_hook(copilot(tool, **args)), blocked)


@pytest.mark.parametrize(
    "payload",
    ["", "not json", '{"toolName": "bash"}', '{"tool_input": "git status"}'],
)
def test_malformed_payloads_are_denied(payload: str) -> None:
    """Fail closed with a JSON denial when the request cannot be read."""
    denied(run_hook(payload))


def test_hook_fails_closed(tmp_path: Path) -> None:
    """Deny on unexpected arguments, without python3, or without the script."""
    payload = claude("Bash", command="ls")
    denied(run_hook(payload, "--vscode"))
    (tmp_path / "cat").symlink_to(shutil.which("cat") or "/bin/cat")
    denied(run_hook(payload, env={"PATH": str(tmp_path)}))
    shutil.copy(HOOK, tmp_path / HOOK.name)
    denied(run_hook(payload, hook=tmp_path / HOOK.name))


def test_registrations_run_the_shim_without_arguments() -> None:
    """Register ``preToolUse`` and ``PreToolUse`` with the same bare command."""
    hooks = json.loads((HOOKS / "agent-guard.json").read_text(encoding="utf-8"))
    assert sorted(hooks["hooks"]) == ["PreToolUse", "preToolUse"]
    entries = [entry for group in hooks["hooks"].values() for entry in group]
    assert {entry["bash"] for entry in entries} == {f"./scripts/{HOOK.name}"}


@pytest.mark.parametrize("script", sorted((HOOKS / "scripts").glob("*.py")), ids=str)
def test_hook_scripts_parse_on_python_3_9(script: Path) -> None:
    """Keep the hooks runnable by the system ``python3`` on macOS, Python 3.9."""
    ast.parse(script.read_text(encoding="utf-8"), feature_version=(3, 9))


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        ({"command": "echo hello"}, None),
        ({"command": "git push"}, None),
        ({"command": "git push -f"}, "prevented you from doing this"),
        ({}, "requires a shell command"),
        ({"command": 123}, "requires a shell command"),
    ],
)
def test_object_tool_args(args: dict, reason: str | None) -> None:
    """Apply the same rules when ``toolArgs`` is an object, as in the cloud agent."""
    result = run_hook(json.dumps({"toolName": "bash", "toolArgs": args}))
    if reason is None:
        allowed(result)
    else:
        assert reason in denied(result)


UPDATE_PATCH = re.compile(
    r"\*\*\* Begin Patch\n\*\*\* Update File: (.+)\n@@\n"
    r"((?:[ +-].*\n)+)\*\*\* End Patch\n"
)


def patch(*sections: str) -> str:
    """Wrap ``sections`` in the envelope of a valid ``apply_patch`` patch."""
    return "".join(("*** Begin Patch\n", *sections, "*** End Patch\n"))


def apply_patch(text: str, root: Path) -> None:
    """Apply a one-file update patch under ``root``, as no applier is installed here."""
    match = UPDATE_PATCH.fullmatch(text)
    assert match, text
    rows, target = match[2].splitlines(), root / match[1]
    old, new = ("".join(f"{r[1:]}\n" for r in rows if r[0] in k) for k in (" -", " +"))
    content = target.read_text()
    assert content.count(old) == 1, (old, content)
    target.write_text(content.replace(old, new))


def patch_payloads(text: str, cwd: Path = REPO_ROOT) -> list[str]:
    """Build each supported ``apply_patch`` payload that carries patch ``text``."""
    forms = (text, json.dumps({"input": text}), {"input": text})
    return [
        json.dumps({"toolName": "apply_patch", "toolArgs": args, "cwd": str(cwd)})
        for args in forms
    ] + [claude("apply_patch", cwd, command=text)]


UPDATE = "*** Update File: README.md\n@@\n-a\n+b\n"


@pytest.mark.parametrize(
    ("sections", "blocked"),
    [
        ([UPDATE, "*** Delete File: tests/old.py\n"], False),
        ([UPDATE, "*** Add File: .github/workflows/x.yml\n+on: push\n"], True),
        (["*** Update File: notes.md\n*** Move to: src/check.sh\n@@\n-a\n+b\n"], True),
        ([], True),
    ],
)
def test_apply_patch_checks_every_path(sections: list, blocked: bool) -> None:
    """Check each file a valid ``apply_patch`` patch names, in every payload form."""
    for payload in patch_payloads(patch(*sections)):
        expect(run_hook(payload), blocked)
    denied(run_hook(copilot("bash", input=patch(UPDATE))))


def test_allowed_apply_patch_applies(tmp_path: Path) -> None:
    """Let a minimal valid patch through and apply it; refuse one with no envelope."""
    text = patch("*** Update File: notes.md\n@@\n alpha\n-beta\n+gamma\n")
    for form in range(4):
        (root := tmp_path / str(form)).mkdir()
        (root / "notes.md").write_text("alpha\nbeta\n")
        allowed(run_hook(patch_payloads(text, root)[form]))
        apply_patch(text, root)
        assert (root / "notes.md").read_text() == "alpha\ngamma\n"
    with pytest.raises(AssertionError):
        apply_patch("*** Update File: notes.md\n@@\n+new\n", root)
