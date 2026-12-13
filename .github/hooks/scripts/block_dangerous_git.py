"""Copilot hook that blocks destructive Git commands.

Reads a ``preToolUse`` or ``PreToolUse`` payload on standard input and prints a JSON
denial when the shell command would push, discard work, delete branches or stashes, or
skip Git hooks. Prints nothing to allow the command. Run through
``block-dangerous-git.sh``, which denies when Python cannot run this script.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shell_words import (
    basename,
    command_index,
    deny,
    nested_command,
    read_payload,
    split_commands,
    tool_name,
    words_of,
)

# Global options of git that take a value.
GIT_VALUE_OPTIONS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--exec-path",
}
PATHSPEC_ALL = {".", "./", ":/", "*", ":"}
# Command words that run the command that follows them, so that any later word may be
# the command that runs.
WRAPPERS = {
    "sudo",
    "doas",
    "env",
    "command",
    "exec",
    "nohup",
    "nice",
    "ionice",
    "timeout",
    "stdbuf",
    "xargs",
    "parallel",
    "find",
    "watch",
    "caffeinate",
    "flock",
    "uv",
    "uvx",
    "pwsh",
    "powershell",
    "powershell.exe",
}


class Blocked(Exception):
    """A command the user has prevented; the message says what it does."""


def short_flags_include(token: str, flag: str, stop: str = "") -> bool:
    """Return whether a cluster of short options such as ``-xfd`` includes ``flag``.

    Args:
        token: the word to inspect.
        flag: the option letter to look for.
        stop: letters that take a value, ending the cluster.
    """
    if not token.startswith("-") or token[1:2] in ("", "-"):
        return False
    for char in token[1:]:
        if char in stop:
            return False
        if char == flag:
            return True
    return False


def check_git(args: list[str]) -> None:
    """Raise Blocked when ``git`` with these arguments is destructive."""
    i = 0
    while i < len(args):
        if args[i] in GIT_VALUE_OPTIONS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            break
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1 :]

    staged = worktree = all_paths = delete = force = hard = skip_next = False
    for token in rest:
        if skip_next:
            skip_next = False
            continue
        if token == "--no-verify":
            raise Blocked("skips Git hooks with --no-verify")
        if token in ("--staged", "-S"):
            staged = True
        elif token in ("--worktree", "-W"):
            worktree = True
        elif token == "--delete":
            delete = True
        elif token == "--force":
            force = True
        elif token == "--hard":
            hard = True
        elif token == "-m":
            # For restore and checkout, -m means --merge and takes no value.
            skip_next = sub not in ("restore", "checkout")
        elif token in ("-F", "--message", "--file"):
            skip_next = True
        all_paths = all_paths or token in PATHSPEC_ALL
        if sub == "commit" and short_flags_include(token, "n", "mFCct"):
            raise Blocked("skips Git hooks with -n")
        force = force or short_flags_include(token, "f")
        delete = delete or short_flags_include(token, "d")
        if short_flags_include(token, "D"):
            delete = force = True

    if sub == "push":
        raise Blocked("pushes to a remote")
    if sub == "reset" and hard:
        raise Blocked("discards changes with reset --hard")
    if sub == "clean" and force:
        raise Blocked("deletes untracked files")
    if sub == "branch" and delete and force:
        raise Blocked("force-deletes a branch")
    if sub == "checkout" and (all_paths or force):
        raise Blocked("discards working-tree changes")
    if sub == "restore" and all_paths and not (staged and not worktree):
        raise Blocked("discards working-tree changes")
    if sub == "stash" and rest[:1] in (["clear"], ["drop"]):
        raise Blocked("deletes stashed changes")


def is_git(word: str) -> bool:
    """Return whether a command word runs Git.

    Matches git, or git.exe on Windows, in any letter case, since PowerShell and
    case-insensitive file systems resolve them all.
    """
    return basename(word).lower() in ("git", "git.exe")


def check_words(words: list[str], expand: bool = True) -> None:
    """Check the words of one simple command.

    Only the command word can run Git: the "git" in "echo git push" is an argument.
    After a wrapper every later word is checked as a command word, and a word holding
    blanks as a command line, unless ``expand`` is false.
    """
    at = command_index(words)
    if at >= len(words):
        return
    nested = nested_command(words[at:])
    if is_git(words[at]):
        check_git(words[at + 1 :])
    elif nested is not None:
        check_command(nested)
    elif expand and basename(words[at]) in WRAPPERS:
        for j in range(at + 1, len(words)):
            if any(char.isspace() for char in words[j]):
                check_command(words[j])
            else:
                check_words(words[j:], expand=False)


def check_command(line: str) -> None:
    """Check every simple command of a shell line."""
    for command in split_commands(line):
        words = words_of(command.text)
        if words:
            check_words(words)


def main() -> None:
    """Deny the payload's shell command when it is destructive."""
    if len(sys.argv) > 1:
        deny(
            "BLOCKED: Git safety hook received unexpected arguments: "
            f"{' '.join(sys.argv[1:])}."
        )
    try:
        payload, args = read_payload()
        command = args["command"]
        if not isinstance(command, str):
            raise TypeError("command is not a string")
    except (ValueError, TypeError, KeyError):
        deny("BLOCKED: Git safety hook received an invalid shell-command payload.")
    # PowerShell separates paths with backslashes and escapes with backticks.
    if tool_name(payload) == "powershell":
        command = command.replace("\\", "/").replace("`", "")
    try:
        check_command(command.replace("\\\n", ""))
    except Blocked as blocked:
        deny(
            f"BLOCKED: '{command}' {blocked}. The user has prevented you from doing "
            "this."
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - any failure must deny, never allow
        deny("BLOCKED: Git safety hook could not evaluate this shell command.")
