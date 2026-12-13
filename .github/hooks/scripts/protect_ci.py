"""CI protection policy: only a human may change the CI files CODEOWNERS lists.

Denies an edit to a protected path, and a shell command that may modify one. Reading
or running protected files is allowed.
"""

from __future__ import annotations

import os
import posixpath
import re
from fnmatch import fnmatchcase
from pathlib import Path

from block_dangerous_git import unstages_only
from shell_words import basename, deny, nested_command, split_commands, unwrap

# Protected paths (the CODEOWNERS entries, and Git's hooks and configuration), matched
# as whole path components in any letter case, as macOS and Windows resolve them.
PROTECTED_PATHS = (
    ".agents", ".github/workflows", ".github/hooks", ".github/agents",
    ".github/actions", ".github/scripts", ".github/CODEOWNERS",
    ".github/copilot-instructions.md", "AGENTS.md", "deployment/bamboo", ".pre-commit",
    ".pre-commit-config.yaml", ".semgrep", "commit-message.yaml", "src/check.sh",
    "src/test_image.sh", "src/run_workflow_tests.sh", ".git/hooks", ".git/config",
    ".git/info",
)  # fmt: skip
PROTECTED = re.compile(
    r"(^|[^A-Za-z0-9_.-])("
    + "|".join(map(re.escape, PROTECTED_PATHS))
    + r")($|[^A-Za-z0-9_.-])",
    re.IGNORECASE,
)
# The repository root, three levels above this script, and the directories in it that
# hold protected paths.
REPO_ROOT = Path(__file__).resolve().parents[3].as_posix()
ANCESTORS = {".github", ".git", "src", "deployment"}
HOME = {"~", "$HOME", "${HOME}", "$PWD", "${PWD}"}
GLOB = re.compile(r"[*?\[{]")

READERS = {
    "cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "wc", "diff",
    "cmp", "ls", "tree", "stat", "file", "nl", "od", "md5", "md5sum", "shasum",
    "sha256sum", "readlink", "realpath", "basename", "dirname", "test", "[", "[[",
    "true", "false", "echo", "printf", "cd", "pwd", "which", "type", "shellcheck",
    "actionlint", "yamllint", "jq", "cut", "sort", "uniq", "column",
    # PowerShell cmdlets that only read.
    "get-content", "gc", "select-string", "sls", "get-childitem", "gci", "dir",
    "get-item", "test-path", "resolve-path", "get-filehash", "select-object",
    "where-object", "sort-object", "write-output", "write-host", "set-location",
}  # fmt: skip
DESTRUCTIVE = {
    "rm", "rmdir", "unlink", "mv", "cp", "rsync", "chmod", "chown", "ln", "truncate",
    "shred", "install", "dd", "tar", "unzip", "patch", "tee", "touch", "sed", "awk",
    "perl", "trash", "gio", "rimraf", "npx", "remove-item", "ri", "del", "erase",
    "move-item", "copy-item", "set-content", "add-content", "out-file", "new-item",
}  # fmt: skip
CHANGES_DIRECTORY = {"cd", "pushd", "set-location", "sl"}
# Commands that run the paths other commands print, as in "ls .github/* | xargs rm".
FEEDERS = {"xargs", "parallel"}
INTERPRETERS = re.compile(r"(python[0-9.]*|bash|sh|zsh|dash)")
GIT_READS = {
    "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree",
    "cat-file", "rev-parse", "shortlog", "describe", "restore --staged",
}  # fmt: skip
GIT_WRITES = {"rm", "mv", "checkout", "restore", "clean", "reset", "stash"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree"}

MODIFIES = (
    "command may modify protected CI files. Only reading or running them is allowed;"
    " CI changes must be made by a human."
)


def relative(word: str, cwd: str) -> str:
    """Return a path operand relative to the repository root when it lies inside."""
    word = word.split("=", 1)[-1] if word.startswith("-") else word
    if word.startswith("~"):
        word = posixpath.expanduser(word)
    # Resolve symbolic links in an absolute path, as REPO_ROOT is resolved.
    real = os.path.realpath(word).replace("\\", "/") if posixpath.isabs(word) else ""
    path = posixpath.normpath(real or posixpath.join(cwd, word))
    inside = path.lower().startswith(REPO_ROOT.lower() + "/")
    return path[len(REPO_ROOT) + 1 :] if inside else path


def names_protected(word: str, cwd: str) -> bool:
    """Return whether a word names a protected path, directly or as a glob."""
    if word.startswith("-") and "=" not in word:
        return False
    path = relative(word, cwd)
    if PROTECTED.search(word) or PROTECTED.search(path):
        return True
    if not GLOB.search(path):
        return False
    pattern = re.sub(r"\{[^}]*\}", "*", path).lower()
    return any(
        fnmatchcase(p.lower(), pattern) or fnmatchcase(p.lower(), pattern + "/*")
        for p in PROTECTED_PATHS
    )


def holds_protected(word: str, cwd: str) -> bool:
    """Return whether a word is a directory holding protected paths.

    That is the repository root, a directory above it, or one of ANCESTORS. A glob
    counts when the directory it lists lies above the root.
    """
    if word.rstrip("/") in HOME:
        return True
    word = word.split("=", 1)[-1] if word.startswith("-") else word
    if word.startswith("-") or "$" in word:
        return False
    glob = GLOB.search(word)
    if glob:
        word = word[: glob.start()].rpartition("/")[0] or "."
    path = relative(word, cwd)
    if not posixpath.isabs(path):
        if not glob and path.lower() in ANCESTORS:
            return True
        path = posixpath.normpath(posixpath.join(REPO_ROOT, path))
    root, path = REPO_ROOT.lower(), path.lower().rstrip("/") or "/"
    return path == "/" or root.startswith(path + "/") or (path == root and not glob)


def git_subcommand(args: list[str]) -> tuple[str, bool]:
    """Return git's subcommand ("restore --staged" if it unstages) and if it writes."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    writes = any(a.startswith(("-c", "--config-env", "--output", "-O")) for a in args)
    sub = args[i] if i < len(args) else ""
    unstages = sub == "restore" and unstages_only(args[i + 1 :])
    return ("restore --staged" if unstages else sub), writes


def reads_or_runs(cmd: list[str], cwd: str) -> bool:
    """Return whether a command naming a protected path only reads or runs it."""
    name, args = basename(cmd[0]).lower(), cmd[1:]
    if names_protected(cmd[0], cwd):
        return not any(names_protected(arg, cwd) for arg in args)
    if name in READERS:
        return True
    if name == "git":
        sub, writes = git_subcommand(args)
        return not writes and sub in GIT_READS
    if INTERPRETERS.fullmatch(name):
        script = next((k for k, arg in enumerate(args) if arg[:1] != "-"), None)
        unsafe = {"-", "-c", "-e", "-m"}.intersection(args)
        return script is not None and not unsafe and reads_or_runs(args[script:], cwd)
    return False


def destructive(cmd: list[str]) -> bool:
    """Return whether a command can delete, move, overwrite or rewrite its operands."""
    name, args = basename(cmd[0]).lower(), cmd[1:]
    if name in DESTRUCTIVE or any(a.startswith("--basetemp") for a in args):
        return True
    if name == "find":
        return any(a in ("-delete", "-exec", "-execdir", "-ok") for a in args)
    if name == "git":
        sub, writes = git_subcommand(args)
        return writes or sub in GIT_WRITES
    return False


class Checker:
    """Checks the commands of one shell line, following cd along it."""

    def __init__(self, cwd: str) -> None:
        """Start from ``cwd``, relative to the repository root."""
        self.cwd = cwd

    def check_line(self, line: str) -> None:
        """Deny the line when one of its commands may modify a protected path."""
        commands = split_commands(line)
        words = [word for command in commands for word in command.words]
        near = any(names_protected(word, self.cwd) for word in words)
        for command in commands:
            for target in command.writes:
                if names_protected(target, self.cwd):
                    deny(f"BLOCKED: command writes to protected CI files. {MODIFIES}")
            cmd = unwrap(command.words)
            # Output may carry protected paths named elsewhere on the line to xargs.
            feeds = {basename(word).lower() for word in command.words} & FEEDERS
            if near and feeds and cmd and not reads_or_runs(cmd, self.cwd):
                deny(f"BLOCKED: command may receive protected CI paths. {MODIFIES}")
            if cmd:
                self.check_command(cmd)

    def check_command(self, cmd: list[str]) -> None:
        """Check one simple command, without its wrappers."""
        if (nested := nested_command(cmd)) is not None:
            # A child shell's cd stays in it; eval runs in this shell.
            cwd = self.cwd
            self.check_line(nested)
            self.cwd = self.cwd if basename(cmd[0]) == "eval" else cwd
            return
        name = basename(cmd[0]).lower()
        holds = any(holds_protected(word, self.cwd) for word in cmd[1:])
        protected = any(names_protected(word, self.cwd) for word in cmd)
        if protected and not reads_or_runs(cmd, self.cwd):
            deny(f"BLOCKED: {MODIFIES}")
        if (destructive(cmd) or "$" in name) and holds:
            deny(f"BLOCKED: command may modify a directory of CI files. {MODIFIES}")
        if name in CHANGES_DIRECTORY:
            operands = [word for word in cmd[1:] if not word.startswith("-")]
            target = operands[-1] if operands else "~"
            unknown = "$" in target or target.startswith("~")
            self.cwd = "." if unknown else relative(target, self.cwd)


def start_directory(cwd: str) -> str:
    """Return the payload's directory relative to the repository root, or "."."""
    cwd = cwd.replace("\\", "/")
    return relative(cwd, ".") if posixpath.isabs(cwd) else "."


def check_edit(path: str, cwd: str) -> None:
    """Deny an edit to a protected path, resolved from ``cwd``."""
    path = posixpath.normpath(path.replace("\\", "/"))
    if names_protected(path, cwd):
        deny(f"BLOCKED: '{path}' is a protected CI file. {MODIFIES}")
