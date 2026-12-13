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

import block_dangerous_git
from shell_words import Command, basename, deny, nested_command, split_commands, unwrap

PROTECTED_PATHS = (
    ".agents",
    ".github/workflows",
    ".github/hooks",
    ".github/agents",
    ".github/actions",
    ".github/scripts",
    ".github/CODEOWNERS",
    ".github/copilot-instructions.md",
    "AGENTS.md",
    "deployment/bamboo",
    ".pre-commit",
    ".pre-commit-config.yaml",
    ".semgrep",
    "commit-message.yaml",
    "src/check.sh",
    "src/test_image.sh",
    "src/run_workflow_tests.sh",
    ".git/hooks",
    ".git/config",
    ".git/info",
)
PROTECTED = re.compile(
    r"(^|[^A-Za-z0-9_.-])("
    + "|".join(map(re.escape, PROTECTED_PATHS))
    + r")($|[^A-Za-z0-9_.-])",
    re.IGNORECASE,
)
REPO_ROOT = Path(__file__).resolve().parents[3].as_posix()
ANCESTORS = {".github", ".git", "src", "deployment"}
HOME = {"~", "$HOME", "${HOME}", "$PWD", "${PWD}"}
GLOB = re.compile(r"[*?\[{]")

READERS = {
    "cat",
    "head",
    "tail",
    "less",
    "more",
    "grep",
    "egrep",
    "fgrep",
    "rg",
    "wc",
    "diff",
    "cmp",
    "ls",
    "tree",
    "stat",
    "file",
    "nl",
    "od",
    "md5",
    "md5sum",
    "shasum",
    "sha256sum",
    "readlink",
    "realpath",
    "basename",
    "dirname",
    "test",
    "[",
    "[[",
    "true",
    "false",
    "echo",
    "printf",
    "cd",
    "pwd",
    "which",
    "type",
    "shellcheck",
    "actionlint",
    "yamllint",
    "jq",
    "cut",
    "sort",
    "uniq",
    "column",
    "get-content",
    "gc",
    "select-string",
    "sls",
    "get-childitem",
    "gci",
    "dir",
    "get-item",
    "test-path",
    "resolve-path",
    "get-filehash",
    "select-object",
    "where-object",
    "sort-object",
    "write-output",
    "write-host",
    "set-location",
}
DESTRUCTIVE = {
    "rm",
    "rmdir",
    "unlink",
    "mv",
    "cp",
    "rsync",
    "chmod",
    "chown",
    "ln",
    "truncate",
    "shred",
    "install",
    "dd",
    "tar",
    "unzip",
    "patch",
    "tee",
    "touch",
    "sed",
    "awk",
    "perl",
    "trash",
    "gio",
    "rimraf",
    "npx",
    "remove-item",
    "ri",
    "del",
    "erase",
    "move-item",
    "copy-item",
    "set-content",
    "add-content",
    "out-file",
    "new-item",
}
CHANGES_DIRECTORY = {"cd", "pushd", "set-location", "sl"}
FEEDERS = {"xargs", "parallel"}
OUTPUT_OPTION = re.compile(r"^(--output(=|$)|-o)")
SORT_OUTPUT = re.compile(r"^-[A-Za-z]*?o(.*)$")
FLAGS = re.compile(r"-[rlinHZ]+")
UNIQ_VALUES = {"-f", "-s", "-w", "--skip-fields", "--skip-chars", "--check-chars"}
INTERPRETERS = re.compile(r"(python[0-9.]*|bash|sh|zsh|dash)")
GIT_READS = {
    "status",
    "diff",
    "log",
    "show",
    "blame",
    "grep",
    "ls-files",
    "ls-tree",
    "cat-file",
    "rev-parse",
    "shortlog",
    "describe",
    "restore --staged",
}
GIT_WRITES = {"rm", "mv", "checkout", "restore", "clean", "reset", "stash"}
GIT_VALUE_OPTIONS = block_dangerous_git.GIT_VALUE_OPTIONS | {"-c", "--config-env"}

MODIFIES = (
    "command may modify protected CI files. Only reading or running them is allowed;"
    " CI changes must be made by a human."
)


def relative(word: str, cwd: str) -> str:
    """Return a path operand relative to the repository root when it lies inside."""
    word = word.split("=", 1)[-1] if word.startswith("-") else word
    if word.startswith("~"):
        word = posixpath.expanduser(word)
    real = os.path.realpath(word).replace("\\", "/") if posixpath.isabs(word) else ""
    path = posixpath.normpath(real or posixpath.join(cwd, word))
    inside = path.lower().startswith(REPO_ROOT.lower() + "/")
    return path[len(REPO_ROOT) + 1 :] if inside else path


def names_protected(word: str, cwd: str) -> bool:
    """Return whether a word names a protected path, directly or as a glob."""
    if word.startswith("-") and "=" not in word:
        return False
    path = relative(word, cwd)
    if PROTECTED.search(word) or (path != word and PROTECTED.search(path)):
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
    unstages = sub == "restore" and block_dangerous_git.unstages_only(args[i + 1 :])
    return ("restore --staged" if unstages else sub), writes


def writes_output(name: str, args: list[str]) -> bool:
    """Return whether a reader writes a file, as in "sort -o FILE" or "uniq IN OUT"."""
    if name == "uniq":
        operands, words = 0, iter(args)
        for arg in words:
            if arg == "--":
                return operands + len(list(words)) > 1
            if arg in UNIQ_VALUES:
                next(words, None)
            elif arg == "-" or arg[:1] != "-":
                operands += 1
        return operands > 1
    if name == "sort":
        return any(OUTPUT_OPTION.match(a) or SORT_OUTPUT.match(a) for a in args)
    return name == "tree" and any(OUTPUT_OPTION.match(a) for a in args)


def scoped(cmd: list[str], cwd: str) -> bool:
    """Recognize literal path lists and grep filename searches with explicit roots."""
    name, words = basename(cmd[0]).lower(), cmd[1:]
    if name == "grep":
        n = next((i for i, w in enumerate(words) if not FLAGS.fullmatch(w)), len(words))
        if "l" not in "".join(words[:n]) or n == len(words) or words[n][:1] == "-":
            return False
        words = words[n + 1 :]
    elif name == "printf" and words and words[0] in (r"%s\n", r"%s\0", "%s "):
        words = words[1:]
    elif name != "echo":
        return False
    return bool(words) and all(
        re.fullmatch(r"[A-Za-z0-9_./][A-Za-z0-9_./-]*", word)
        and not holds_protected(word, cwd)
        and not names_protected(word, cwd)
        for word in words
    )


def reads_or_runs(cmd: list[str], cwd: str) -> bool:
    """Return whether a command naming a protected path only reads or runs it."""
    name, args = basename(cmd[0]).lower(), cmd[1:]
    if names_protected(cmd[0], cwd):
        return not any(names_protected(arg, cwd) for arg in args)
    if name in READERS:
        return not writes_output(name, args)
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


def check_commands(commands: list[Command], cwd: str) -> str:
    """Check a shell line and return its final directory for callers using eval."""
    producer = []
    for command in commands:
        if any(names_protected(path, cwd) for path in command.writes):
            deny(f"BLOCKED: command writes to protected CI files. {MODIFIES}")
        cmd = unwrap(command.words)
        wrappers = command.words[: -len(cmd)]
        feeds = wrappers and any(basename(w).lower() in FEEDERS for w in wrappers)
        if feeds and not reads_or_runs(cmd, cwd):
            piped = command.piped and not command.redirected_input and producer
            file_input = any(w.startswith(("-a", "--arg-file")) for w in wrappers)
            if file_input or not piped or not scoped(producer, cwd):
                deny(f"BLOCKED: command may receive protected CI paths. {MODIFIES}")
        producer = [] if feeds else cmd
        if not cmd:
            continue
        name = basename(cmd[0]).lower()
        if (nested := nested_command(cmd)) is not None:
            child = check_commands(split_commands(nested), cwd)
            if name == "eval":
                cwd = child
            continue
        if name == "sort":
            cmd = cmd + [m[1] for a in cmd[1:] if (m := SORT_OUTPUT.match(a)) and m[1]]
        if any(names_protected(w, cwd) for w in cmd) and not reads_or_runs(cmd, cwd):
            deny(f"BLOCKED: {MODIFIES}")
        if (destructive(cmd) or "$" in name) and any(
            holds_protected(w, cwd) for w in cmd[1:]
        ):
            deny(f"BLOCKED: command may modify a directory of CI files. {MODIFIES}")
        if name in CHANGES_DIRECTORY:
            target = next((w for w in reversed(cmd[1:]) if not w.startswith("-")), "~")
            unknown = "$" in target or target.startswith("~")
            cwd = "." if unknown else relative(target, cwd)
    return cwd


def start_directory(cwd: str) -> str:
    """Return the payload's directory relative to the repository root, or "."."""
    cwd = cwd.replace("\\", "/")
    return relative(cwd, ".") if posixpath.isabs(cwd) else "."


def check_edit(path: str, cwd: str) -> None:
    """Deny an edit to a protected path, resolved from ``cwd``."""
    path = posixpath.normpath(path.replace("\\", "/"))
    if names_protected(path, cwd):
        deny(f"BLOCKED: '{path}' is a protected CI file. {MODIFIES}")
