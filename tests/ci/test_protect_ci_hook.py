"""Tests for the Copilot hook that keeps agents from editing CI files."""

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK = REPO_ROOT / ".github/hooks/scripts/protect-ci.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("python3") is None,
    reason="python3 is required by the CI protection hook",
)

PROTECTED = [
    ".github/workflows/check.yml",
    ".git/config",
    ".git/info/exclude",
    ".github/hooks/scripts/protect-ci.sh",
    ".github/actions/setup-nextflow/action.yml",
    ".github/scripts/check_pr_body.py",
    ".github/CODEOWNERS",
    "src/check.sh",
    "src/test_image.sh",
    "src/run_workflow_tests.sh",
]

CASE_VARIANTS = [
    "agents.md",
    "Src/check.sh",
    ".GitHub/workflows/check.yml",
    "/repo/.github/HOOKS/protect-ci.sh",
]

UNPROTECTED = [
    r"C:\repo\docs\README.md",
    "src/precision_toolkit/__init__.py",
    "docs/README.md",
    "README.md",
    "src/checks.sh",
    ".github/workflows_old/check.yml",
]

EQUIVALENT_SPELLINGS = [
    ".github/./workflows/check.yml",
    ".github//workflows/check.yml",
    "src/./check.sh",
    "src/../src/check.sh",
    ".github/hooks/../workflows/check.yml",
    "/repo/.github/hooks/../workflows/check.yml",
    ".github/hooks",
    ".pre-commit",
]

DENIED_COMMANDS = [
    "git restore .",
    "git restore --pathspec-from-file=paths.txt",
    "git checkout HEAD --pathspec-from-file -",
    "git restore -SW --pathspec-fr=paths.txt",
    "git restore -- ':(top)*'",
    "git checkout HEAD -- ':(top,glob)**'",
    "git restore -- ':/*'",
    "git restore -- ':(exclude)README.md'",
    "git restore -- ':(top)src/chec?.sh'",
    "printf '[core]\\n\\thooksPath = /dev/null\\n' >> .git/config",
    "sed -i '' 's/x/y/' .git/config",
    "git restore --staged -qW .",
    "git restore --staged --worktree -- src/check.sh",
    "git restore -- src/check.sh",
    "git restore -S --no-staged .",
    "git restore -- . -S",
    "git restore -sHEADS .",
    "rm -rf .github/hooks",
    "rm -rf .github/workflows",
    "rm -rf .pre-commit",
    "rm -rf .github",
    "rm -rf src",
    "rm -rf src/*",
    "rm -rf deployment",
    "mv .github /tmp/github",
    "find .github -delete",
    "git rm -r .github",
    "rm src/../src/check.sh",
    "rm .github/hooks/../workflows/check.yml",
    "sed -i '' 's/a/b/' src/./check.sh",
    "echo x > .github/./workflows/check.yml",
    "echo x >| src/check.sh",
    "echo x &> src/check.sh",
    "echo x >> AGENTS.md",
    "rm src/che\\\nck.sh",
    "tee src/check.sh",
    "uv run python .github/scripts/check_summary.py junit x.xml --summary AGENTS.md",
    "python3 .github/scripts/check_summary.py junit x.xml --summary=src/check.sh",
    "cd src && python ../.github/scripts/check_summary.py junit x --summary=check.sh",
    "src/test_image.sh sif .github/workflows/check.yml",
    "bash src/test_image.sh sif AGENTS.md",
    "cp /tmp/check.sh src/check.sh",
    "git checkout -- src/check.sh",
    "cd /repo && rm -f commit-message.yaml",
    "cd .github && rm -rf workflows hooks",
    "cd .github; rm -rf workflows",
    "cd src && rm check.sh",
    "cd src && if false; then cd ..; fi; touch check.sh",
    "cd src && true || cd ..; touch check.sh",
    "cd src && false && cd ..; touch check.sh",
    "if true; then cd src; else cd docs; fi; touch check.sh",
    "cd src >/dev/null && rm check.sh",
    "cd src 2> errors.log && echo x > check.sh",
    "pushd .github > /dev/null && rm -rf workflows",
    "cd src && (cd .. && pwd); touch check.sh",
    "cd src && bash -c 'cd .. && ls src/check.sh'; touch check.sh",
    "cd src && echo $(cd .. && pwd); touch check.sh",
    "(cd src && (cd .. && pwd); touch check.sh)",
    "eval 'cd src'; touch check.sh",
    "cd src && rm -rf .",
    "cd .github/workflows && echo x > check.yml",
    "cd .github && echo x > workflows/check.yml",
    "pushd .github && rm -rf hooks",
    "cd -- src && mv check.sh old.sh",
    "D=.github; cd $D && echo x > workflows/check.yml",
    "rm agents.md",
    "rm Src/check.sh",
    "RM -rf .GitHub/workflows",
    "FOO=1 rm .semgrep/rules.yml",
    "sudo rm AGENTS.md",
    "python3 -c \"from pathlib import Path; Path('src/check.sh').write_text('')\"",
    "uv run python -c \"import shutil; shutil.rmtree('.github')\"",
    "perl -e 'unlink \"src/check.sh\"'",
    'bash -c "rm -rf .github/hooks"',
    'bash -lc "rm -rf src"',
    "eval 'rm src/check.sh'",
    'echo "$(rm src/check.sh)"',
    "echo $(rm src/check.sh)",
    "git diff --output=src/check.sh",
    "git diff --output src/check.sh HEAD",
    "git -C src diff --output=check.sh",
    "cd src && git diff --output=check.sh",
    "cd .github && uv run pytest --basetemp=workflows",
    "cd docs && pytest --basetemp=..",
    "git -c diff.external=rm diff src/check.sh",
    "git -cdiff.external='rm -f src/check.sh; true' diff -- src/check.sh",
    "git grep -Orm pattern -- src/check.sh",
    "xxd -r /tmp/patch.hex src/check.sh",
    "xxd /tmp/input.bin src/check.sh",
    "tree -o src/check.sh docs",
    "less -o src/check.sh /tmp/input.txt",
    "rg --pre rm pattern src/check.sh",
    "pytest --basetemp .github/hooks",
    "uv run pytest --basetemp=src",
    'pwsh -c "Remove-Item -Recurse .github"',
    "ls -d .github/* | xargs rm -rf",
    "echo .github | xargs -I{} rm -rf {}",
    "rm -rf $(ls -d .github)",
    "rm -rf `echo .github`",
    "echo 'rm -rf .github' | sh",
    "ls -d .github/* | python3",
    'ls .github/hooks | while read f; do rm "$f"; done',
    "ls -d .github/* | parallel rm -rf",
    "cat src/check.sh | sed -i '' 's/a/b/' /tmp/x",
    'echo x > src/"check.sh"',
    "echo x > src/'check.sh'",
    "echo x > src/che\\ck.sh",
    'echo x > "src/check.sh"',
    "echo x > src/$'check.sh'",
    "echo x > src/$'\\x63heck.sh'",
    'echo x > $"src/check.sh"',
    'echo x > ".github"/workflows/check.yml',
    'echo x > src/"."/check.sh',
    'rm -rf ".git"hub',
    "cp /tmp/x A\\GENTS.md",
    "rm -rf .github/work*",
    "rm src/chec?.sh",
    "rm src/[c]heck.sh",
    "rm -rf .git*",
    "rm -rf */check.sh",
    "rm -rf ./src/*.sh",
    "rm -rf /repo/.github/w*",
    "rm -rf .github/**/x",
    "rm AGENTS.{md,txt}",
    "echo x > src/chec?.sh",
    "mv AGENTS.* /tmp",
    "ls -d .git* | xargs rm -rf",
    "rm -rf build && rg 'foo|bar' .github | xargs rm",
    'rm -rf "$(echo .github)"',
    'bash -c "ls -d .github/* | xargs rm -rf"',
    "eval 'ls -d .github/* | xargs rm -rf'",
    'echo "$(rm src/check.sh)"',
    "2>/dev/null rm src/check.sh",
    'echo "$(cat src/check.sh; rm src/check.sh)"',
    'echo "x $(echo "a; b"; rm -rf .github) y"',
    "bash <<'EOF'\nrm src/check.sh\nEOF",
    "sh << EOF\nrm -rf .github\nEOF",
    "python3 - <<'EOF'\nopen('src/check.sh', 'w')\nEOF",
    "git apply <<'EOF'\n+++ b/.github/workflows/check.yml\nEOF",
    "cat <<EOF > notes.md\n$(rm src/check.sh)\nEOF",
    "cat > .github/workflows/check.yml <<'EOF'\nname: x\nEOF",
    "sudo -u root rm -rf .github",
    "sudo -E -u root -- rm -rf src",
    "env -u HOME rm -rf .github",
    "timeout 5 rm -rf deployment",
    "nice -n 5 sudo -u root mv .github /tmp/x",
    "sudo -s 'rm -rf .github'",
    "watch -n 1 rm -rf .github",
    "ls -d .github/* | sudo -u root xargs rm",
    "echo ok\t# don't delete\nrm src/check.sh",
    "echo ok;#don't\nrm -rf .github",
    "echo a\\\t#; rm -rf .github",
    "$'rm' -rf .github",
    "r$'\\x6d' -rf .github",
    "echo $'it\\'s'; rm src/check.sh",
    "$(echo rm) .github/workflows/check.yml",
    "`echo rm` src/check.sh",
    "X=rm; $X -rf .github",
    "sudo $(echo rm) -rf .github",
    'find . -name "*.yml" -delete',
    "find . -name '*.sh' -exec sed -i '' s/a/b/ {} +",
    "rm -rf .",
    "rm -rf ./",
    "rm -rf ..",
    "rm -rf ../*",
    f"cd .. && rm -rf {REPO_ROOT.name}",
    f"rm -rf {REPO_ROOT}",
    f"rm -rf {REPO_ROOT.parent}",
    "rm -rf /",
    'rm -rf "$PWD"',
    'rm -rf "$(pwd)"',
    "cp /tmp/AGENTS.md .",
    "chmod -R a-w .",
    "git ls-files -z | xargs -0 sed -i '' s/a/b/",
    "git -c core.quotepath=off ls-files | xargs sed -i s/x/y/",
    "git --config-env core.quotepath=QP ls-files | xargs sed -i s/x/y/",
    "git -c core.whitespace=nowarn apply /tmp/p.diff",
    "uv run git ls-files | xargs sed -i '' s/a/b/",
    "uv run --frozen -- git ls-files | xargs sed -i '' s/a/b/",
    "ls | xargs rm -rf",
    "find . -name '*.yml' | xargs rm",
    "rg -l foo | xargs sed -i '' s/a/b/",
    "sed -i '' s/a/b/ $(git ls-files)",
    "rm .git/hooks/pre-commit",
    "chmod -x .git/hooks/commit-msg",
    "mv .git/hooks /tmp/hooks",
    "cd .git && rm -rf hooks",
    "trash .github",
    "npx rimraf .github",
    "gio trash .github",
    "npm exec rimraf .github",
    "time -p rm -rf .github",
    "coproc rm -rf .github",
    "cat src/check.sh > .github/workflows/x.yml",
    "cat src/check.sh > $OUT",
    "cat src/check.sh > .github/work*",
    "src/check.sh 2>&1 >AGENTS.md",
    "rm -rf .git",
    "git apply /tmp/p.diff",
    "git am /tmp/p.mbox",
    "git apply --check --apply /tmp/p.diff",
    "cat /tmp/p.diff | patch -p1",
    "patch -p1 < /tmp/p.diff",
    "patch -d src -p1 < /tmp/p.diff",
    "tar xf /tmp/x.tar",
    "tar -xzf /tmp/x.tgz",
    "tar xf /tmp/x.tar -C $OUT",
    "tar -xPf /tmp/x.tar -C /tmp/out",
    "unzip -o /tmp/x.zip",
    "unzip -: /tmp/x.zip -d /tmp/out",
    "7z x /tmp/x.7z",
    "cpio -idv < /tmp/x.cpio",
    "cd src && tar xf /tmp/x.tar",
    "bash -c 'git apply /tmp/p.diff'",
    "echo /tmp/p.diff | xargs git apply",
    "find /tmp -name '*.tar' -exec tar xf {} \\;",
]

ALLOWED_COMMANDS = [
    "sudo -u root cat src/check.sh",
    "cat .git/config",
    "git config user.name someone",
    "rm -rf build\t# not .github",
    "echo '# .github' && ls",
    "cat src/check.sh",
    "cat src/check.sh 2>/dev/null",
    "cat src/check.sh 2>&1 | head",
    "head -n 5 .pre-commit-config.yaml",
    "ls .github/hooks",
    "grep -rn pytest .github",
    "rg -n 'rm -rf .github' docs",
    "git diff -- src/check.sh",
    "src/check.sh",
    "./src/check.sh",
    "bash src/check.sh",
    "uv sync --locked --group dev && src/check.sh",
    "python3 .github/scripts/check_pr_body.py body.md",
    "uv run python .github/scripts/check_pr_body.py body.md",
    "uv run python .github/scripts/check_summary.py junit x.xml --summary /tmp/out.md",
    "src/test_image.sh sif /tmp/out.sif",
    "uv run pytest tests/ci",
    "uv run ruff check src",
    "rm -rf src/precision_toolkit/__pycache__",
    "mv a.py src/precision_toolkit/a.py",
    "echo 'a>b' && cat AGENTS.md",
    "git log -p -- src/check.sh",
    "xxd src/check.sh",
    "xxd -l 16 src/check.sh",
    "less src/check.sh",
    "rg -n pytest src/check.sh",
    "src/check.sh 2>&1 | tee /tmp/check.log",
    "grep -rn pytest .github | sort | uniq -c | head",
    "rm -rf build && ls .github",
    'cat src/"check.sh"',
    'echo x > src/"checks.sh"',
    "rm -rf build && rg 'foo|bar' .github",
    'rm -rf build && grep -E "a|b" src/check.sh',
    "rm -rf build || ls .github",
    "rm -rf build/*",
    "rm -f *.pyc",
    "rm -rf src/precision_toolkit/*/__pycache__",
    "cat src/chec?.sh",
    "ls .git*",
    'echo "$(cat src/check.sh)"',
    "cat <<'EOF'\nrm -rf .github\nEOF",
    "cat > docs/notes.md <<'EOF'\nNever run rm src/check.sh or rm -rf .github.\nEOF",
    "cd src && ./check.sh",
    "cd src && if false; then cd ..; fi; cat check.sh",
    "if true; then cd docs; else cd tests; fi; touch notes.txt",
    "cd docs > /dev/null && touch check.sh",
    "cd src && git diff --output=changes.patch",
    "(cd src && pwd); touch check.sh",
    "bash -c 'cd src && pwd'; touch check.sh",
    "(cd src); (touch check.sh)",
    "cd src && bash check.sh",
    "cd .github && ls workflows",
    "cd build && rm -rf out",
    'cd "$(mktemp -d)" && rm -rf out',
    "cd src/precision_toolkit && rm -rf __pycache__",
    'find . -name "*.py"',
    "find . -name '*.pyc' -print",
    "rm -rf ../other-repo/build",
    "git restore --staged .",
    "git restore --staged src/check.sh",
    "git restore -qS -- .github/workflows/check.yml",
    "git restore --staged --pathspec-from-file=paths.txt",
    "git restore -- --pathspec-from-file=literal",
    "git restore --staged -- ':(top)*'",
    "git restore -- ':(top)docs/README.md'",
    "git restore -qS .",
    "git restore -W --no-worktree -S .",
    "git add .",
    "ls | wc -l",
    "git ls-files | grep check",
    "uv run git ls-files | grep check",
    "git diff --name-only -- docs | xargs cat",
    '"$VIRTUAL_ENV/bin/python" -m pytest',
    "ls .git/hooks",
    "src/check.sh > /tmp/check.log 2>&1",
    "src/check.sh >/tmp/check.log 2>&1",
    "cat .github/workflows/check.yml > /tmp/x",
    "uv sync --locked --group dev && src/check.sh &> /tmp/check.log",
    "time -p src/check.sh",
    "trash build",
    "cat .git/HEAD",
    "git apply --check /tmp/p.diff",
    "git apply --stat /tmp/p.diff",
    "git am --abort",
    "tar tf /tmp/x.tar",
    "tar czf /tmp/out.tgz docs",
    "tar xf /tmp/x.tar -C /tmp/out",
    "tar xf /tmp/x.tar -C build",
    "unzip -l /tmp/x.zip",
    "unzip /tmp/x.zip -d /tmp/out",
    "cd /tmp && tar xf x.tar",
    "patch --dry-run -p1 < /tmp/p.diff",
    "patch -d /tmp/other -p1 < /tmp/p.diff",
    "xargs grep patch",
    "find . -name patch",
]

DENIED_POWERSHELL = [
    "Remove-Item -Recurse .github",
    "Remove-Item -Recurse -Force .github\\workflows",
    "remove-item .GitHub",
    "ri src\\check.sh",
    "del src/check.sh",
    "Get-ChildItem .github -Recurse | Remove-Item -Force",
    "Set-Location src; Remove-Item check.sh",
    "Set-Content src/check.sh ''",
    "Get-Content x.txt > src/check.sh",
    "Copy-Item x.sh src/check.sh",
    "Set-Content src/che`ck.sh ''",
    "Remove-Item -Recurse .git`hub",
    "Remove-Item -Recurse -Force .",
    "Remove-Item -Recurse ..",
]

ALLOWED_POWERSHELL = [
    "Get-Content src/check.sh",
    "get-content .github\\workflows\\check.yml",
    "Get-ChildItem .github -Recurse | Select-String pytest",
    "git diff -- src/check.sh",
    ".\\src\\check.sh",
    "bash src/check.sh",
    "Remove-Item -Recurse build",
]


def run_hook(
    payload: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the hook with ``payload`` on stdin."""
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def powershell_payload(command: str) -> str:
    """Build a Copilot CLI style PowerShell payload."""
    return json.dumps(
        {"toolName": "powershell", "toolArgs": json.dumps({"command": command})}
    )


def edit_payload(path: str) -> str:
    """Build a Copilot CLI style edit payload."""
    return json.dumps({"toolName": "edit", "toolArgs": json.dumps({"path": path})})


def bash_payload(command: str, cwd: Path | None = None) -> str:
    """Build a ``PreToolUse`` alias style shell payload, run from ``cwd`` if given."""
    payload: dict[str, object] = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if cwd is not None:
        payload["cwd"] = str(cwd)
    return json.dumps(payload)


def assert_denied(result: subprocess.CompletedProcess[str]) -> None:
    """Check the Copilot denial contract: JSON on stdout and exit status 0."""
    assert result.returncode == 0, result
    decision = json.loads(result.stdout)
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"].startswith("BLOCKED:")


def assert_allowed(result: subprocess.CompletedProcess[str]) -> None:
    """Check that Copilot continues with no decision and no hook error."""
    assert result.returncode == 0, result
    assert result.stdout == ""


@pytest.mark.parametrize("path", PROTECTED)
def test_edits_to_protected_paths_are_denied(path: str) -> None:
    """Deny file edits to every executable CI path."""
    assert_denied(run_hook(edit_payload(path)))


@pytest.mark.parametrize("path", PROTECTED)
def test_shell_writes_to_protected_paths_are_denied(path: str) -> None:
    """Deny shell commands that write to a protected path."""
    assert_denied(run_hook(bash_payload(f"echo x > {path}")))


@pytest.mark.parametrize("path", CASE_VARIANTS)
def test_edits_to_case_variants_of_protected_paths_are_denied(path: str) -> None:
    """Another letter case of a protected path is the same file on macOS and Windows."""
    assert_denied(run_hook(edit_payload(path)))


@pytest.mark.parametrize("path", UNPROTECTED)
def test_edits_elsewhere_are_allowed(path: str) -> None:
    """Let edits outside the protected paths through."""
    assert_allowed(run_hook(edit_payload(path)))


@pytest.mark.parametrize("tool", ["Edit", "Write"])
def test_windows_file_paths_are_protected(tool: str) -> None:
    """File tools may supply Windows paths independently of the active shell."""
    args = {"file_path": r"C:\repo\.github\workflows\check.yml"}
    assert_denied(run_hook(json.dumps({"tool_name": tool, "tool_input": args})))


@pytest.mark.parametrize("path", EQUIVALENT_SPELLINGS)
def test_equivalent_spellings_of_protected_paths_are_denied(path: str) -> None:
    """Normalize ``.``, ``..`` and repeated slashes before checking edits."""
    assert_denied(run_hook(edit_payload(path)))


@pytest.mark.parametrize("command", DENIED_COMMANDS)
def test_commands_that_may_modify_protected_paths_are_denied(command: str) -> None:
    """Deny writes, deletions and interpreter code aimed at protected paths."""
    assert_denied(run_hook(bash_payload(command)))


@pytest.mark.parametrize("home", ["~", "~/"])
def test_home_is_protected_outside_checkout(
    home: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Protect the home directory even when it does not contain the checkout."""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert_denied(run_hook(bash_payload(f"rm -rf {home}")))


@pytest.mark.parametrize("command", ALLOWED_COMMANDS)
def test_reading_or_running_protected_paths_is_allowed(command: str) -> None:
    """Let shell commands that only read or run protected paths through."""
    assert_allowed(run_hook(bash_payload(command)))


@pytest.mark.parametrize(
    ("cwd", "command", "denied"),
    [
        ("src", "rm check.sh", True),
        ("src", "if false; then cd ..; fi; touch check.sh", True),
        ("src", "git diff --output=check.sh", True),
        ("docs", "git diff --output=check.sh", False),
        ("src", "echo x > check.sh", True),
        (".github", "rm -rf workflows", True),
        ("docs", "rm -rf ..", True),
        ("docs", "rm -rf .", False),
        ("docs", "find . -name '*.txt' -delete", False),
        ("src/precision_toolkit", "rm -rf __pycache__", False),
    ],
)
def test_paths_resolve_from_the_agents_directory(
    cwd: str, command: str, denied: bool
) -> None:
    """Resolve relative paths from the directory in the payload's ``cwd``."""
    result = run_hook(bash_payload(command, REPO_ROOT / cwd))
    if denied:
        assert_denied(result)
    else:
        assert_allowed(result)


@pytest.mark.parametrize(
    ("cwd", "command"),
    [
        ("link", "rm -rf ."),
        ("link/docs", "rm -rf .."),
        (".", "rm -rf link"),
        (".", "rm -rf link/"),
    ],
)
def test_paths_through_symlinks_resolve_to_the_repository(
    cwd: str, command: str, tmp_path: Path
) -> None:
    """Treat a path through a symbolic link to the checkout as the checkout."""
    (tmp_path / "link").symlink_to(REPO_ROOT, target_is_directory=True)
    command = command.replace("link", str(tmp_path / "link"))
    assert_denied(run_hook(bash_payload(command, tmp_path / cwd)))


@pytest.mark.parametrize("command", DENIED_POWERSHELL)
def test_powershell_commands_near_protected_paths_are_denied(command: str) -> None:
    """Deny PowerShell commands other than reads on a line near protected paths."""
    assert_denied(run_hook(powershell_payload(command)))


@pytest.mark.parametrize("command", ALLOWED_POWERSHELL)
def test_powershell_reads_and_runs_are_allowed(command: str) -> None:
    """Let PowerShell read or run protected paths and work elsewhere."""
    assert_allowed(run_hook(powershell_payload(command)))


@pytest.mark.parametrize("payload", ["", "not json", '{"toolName": "edit"}'])
def test_malformed_payloads_are_denied(payload: str) -> None:
    """Fail closed with a JSON denial when the request cannot be read."""
    assert_denied(run_hook(payload))


def test_denies_without_python(tmp_path: Path) -> None:
    """Emit a valid JSON denial even when ``python3`` is not on ``PATH``."""
    (tmp_path / "cat").symlink_to(shutil.which("cat") or "/bin/cat")
    assert_denied(run_hook(edit_payload("README.md"), env={"PATH": str(tmp_path)}))


def test_denies_without_the_python_script(tmp_path: Path) -> None:
    """Fail closed when the Python script is not beside the shim."""
    hook = tmp_path / HOOK.name
    shutil.copy(HOOK, hook)
    result = subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(hook)],
        input=bash_payload("ls"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert_denied(result)


def codeowned_paths() -> list[str]:
    """Return a file path under each CODEOWNERS entry."""
    lines = (REPO_ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines()
    entries = [line.split()[0].lstrip("/") for line in lines if line.strip()]
    return [f"{e}file" if e.endswith("/") else e for e in entries]


@pytest.mark.parametrize("path", codeowned_paths())
def test_every_code_owned_path_is_protected(path: str) -> None:
    """Keep the hook's protected paths in step with CODEOWNERS."""
    assert_denied(run_hook(edit_payload(path)))


@pytest.mark.parametrize(
    "script", sorted((REPO_ROOT / ".github/hooks/scripts").glob("*.py")), ids=str
)
def test_hook_scripts_parse_on_python_3_9(script: Path) -> None:
    """Keep the hooks runnable by the system ``python3`` on macOS, Python 3.9."""
    ast.parse(script.read_text(encoding="utf-8"), feature_version=(3, 9))


@pytest.mark.parametrize(
    ("cwd", "args", "denied"),
    [
        (".github/workflows", {"file_path": "check.yml"}, True),
        ("src", {"filePath": "check.sh"}, True),
        ("docs", {"path": "../.github/workflows/check.yml"}, True),
        ("docs", {"file_path": "check.yml"}, False),
        (".github/workflows", {"file_path": "../../README.md"}, False),
        (".", {}, True),
        (".", {"command": "ignored"}, True),
        (".", {"path": " "}, True),
        (".", {"path": 123}, True),
    ],
)
def test_edit_target(cwd: str, args: dict, denied: bool) -> None:
    """Resolve edits from the request directory and reject missing or invalid paths."""
    payload = {"tool_name": "Edit", "cwd": str(REPO_ROOT / cwd), "tool_input": args}
    result = run_hook(json.dumps(payload))
    if denied:
        assert_denied(result)
    else:
        assert_allowed(result)
