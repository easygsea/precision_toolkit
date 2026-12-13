"""Copilot hook that blocks destructive Git commands.

Reads a ``preToolUse`` or ``PreToolUse`` payload on standard input and prints a JSON
denial when the shell command would push, discard work, delete branches, stashes or
reflog entries, or skip or remove Git hooks. Prints nothing to allow the command. Run
through ``block-dangerous-git.sh``, which denies when Python cannot run this script.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shell_words import (
    REDIRECT,
    REDIRECT_WITH_TARGET,
    SHELLS,
    basename,
    built_at_run_time,
    command_index,
    decode_ansi_c,
    deny,
    here_strings,
    nested_command,
    read_payload,
    split_commands,
    tool_name,
    unwrap,
    words_of,
)

# Global options of git that take a value.
GIT_VALUE_OPTIONS = {
    "-C",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--exec-path",
}
PATHSPEC_ALL = {".", "./", ":/", "*", ":"}
# Configuration that can point Git at other hooks, or none: core.hooksPath, or a file
# included with include.path or includeIf.<condition>.path that may set it.
HOOK_CONFIG = re.compile(
    r"core\.hookspath|include\.path|includeif\..*\.path", re.IGNORECASE
)
# Configuration that lets git clean delete files without -f.
CLEAN_CONFIG = re.compile(r"clean\.requireforce", re.IGNORECASE)
# Configuration that defines an alias, which runs any command under another name.
ALIAS_CONFIG = re.compile(r"alias\..*", re.IGNORECASE)
ALIAS_IN_TEXT = re.compile(r"(?<![\w.-])alias\.", re.IGNORECASE)
# Environment variables that set configuration for every Git command that sees them.
CONFIG_ENV = re.compile(r"^GIT_CONFIG_(PARAMETERS|KEY_[0-9]+)=")
# Environment variables that make pre-commit skip some or all of its hooks.
SKIP_ENV = re.compile(r"^(SKIP|PRE_COMMIT_ALLOW_NO_CONFIG)=\S")
# Wrappers that add arguments of their own, read from standard input or given after
# ":::", to the command they run.
ARG_FEEDERS = {"xargs", "parallel"}
# Git subcommands that stay harmless whatever arguments are added to them.
FED_SAFE = {
    "add", "annotate", "blame", "cat-file", "check-attr", "check-ignore", "diff",
    "grep", "hash-object", "log", "ls-files", "mv", "rev-parse", "rm", "shortlog",
    "show", "status",
}  # fmt: skip
# Commands that set environment variables for later commands.
EXPORTERS = {"export", "declare", "typeset", "local", "readonly", "setenv"}
ALIAS_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
MAX_ALIAS_DEPTH = 10
# git config options that only read, and subcommands that only read when they come
# first.
CONFIG_READ_OPTIONS = {
    "--get",
    "--get-all",
    "--get-regexp",
    "--get-urlmatch",
    "-l",
    "--list",
}
CONFIG_READ_SUBCOMMANDS = {"get", "list"}
# git config options that take the next word as their value.
CONFIG_VALUE_OPTIONS = {
    "-f",
    "--file",
    "--blob",
    "-t",
    "--type",
    "--default",
    "--comment",
    "--value",
}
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

# Names of pre-commit, and the interpreters that run it as "python -m pre_commit".
PRE_COMMIT = {"pre-commit", "pre-commit.exe"}
PYTHONS = re.compile(r"python[0-9.]*(\.exe)?", re.IGNORECASE)

# Programs that run the commands they read on standard input.
STDIN_RUNNERS = SHELLS | {"pwsh", "powershell", "powershell.exe"}
PRINTF_STRING = re.compile(r"%[sb]")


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


def is_option(token: str, option: str) -> bool:
    """Return whether ``token`` is the long ``option`` or a prefix Git accepts for it.

    Git takes any unambiguous prefix of a long option, so "--har" means "--hard".
    """
    name = token.split("=", 1)[0]
    return name not in ("-", "--") and name.startswith("--") and option.startswith(name)


def guarded_config(key: str) -> str | None:
    """Return what a configuration key controls when the hook guards it, else None."""
    key = key.strip()
    if HOOK_CONFIG.fullmatch(key):
        return "the Git hooks configuration"
    if CLEAN_CONFIG.fullmatch(key):
        return "the clean.requireForce safeguard"
    if ALIAS_CONFIG.fullmatch(key):
        return "a Git alias"
    return None


def check_config(entry: str) -> None:
    """Raise Blocked when a ``-c`` or ``--config-env`` entry sets guarded config."""
    what = guarded_config(entry.split("=", 1)[0])
    if what:
        raise Blocked(f"overrides {what}")


def check_git_config(args: list[str]) -> None:
    """Raise Blocked when ``git config`` with these arguments may set guarded config."""
    what = next((w for w in map(guarded_config, args) if w), None)
    if what is None:
        return
    if args[0] in CONFIG_READ_SUBCOMMANDS:
        return
    # Sort the words into options and operands, so that an option's value, such as
    # "--file --get", or an operand, such as "core.hooksPath get", is never taken for
    # a read option.
    options, operands = [], []
    i = 0
    while i < len(args):
        if args[i] == "--":
            operands += args[i + 1 :]
            break
        if args[i].startswith("-"):
            options.append(args[i])
            i += 2 if args[i] in CONFIG_VALUE_OPTIONS else 1
        else:
            operands.append(args[i])
            i += 1
    if any(option in CONFIG_READ_OPTIONS for option in options) or (
        not options and len(operands) == 1
    ):
        return
    raise Blocked(f"changes {what}")


def git_subcommand_index(args: list[str]) -> int:
    """Return the index of git's subcommand after its global options.

    Checks each ``-c`` and ``--config-env`` entry on the way. Returns ``len(args)``
    when there is no subcommand.
    """
    i = 0
    while i < len(args):
        if args[i] in ("-c", "--config-env"):
            check_config(args[i + 1] if i + 1 < len(args) else "")
            i += 2
        elif args[i].startswith("--config-env="):
            check_config(args[i][len("--config-env=") :])
            i += 1
        elif args[i].startswith("-c"):
            check_config(args[i][2:])
            i += 1
        elif args[i] in GIT_VALUE_OPTIONS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            break
    return min(i, len(args))


def git_alias(global_args: list[str], name: str) -> str | None:
    """Return what the Git alias ``name`` expands to, or None when Git runs no alias.

    Git runs a built-in or installed command of that name in preference to an alias,
    so an alias that shares such a name is ignored here as well.
    """
    if not ALIAS_NAME.fullmatch(name):
        return None
    repo: list[str] = []
    for k, arg in enumerate(global_args):
        if arg in ("-C", "--git-dir", "--work-tree") and k + 1 < len(global_args):
            repo += [arg, global_args[k + 1]]
    try:
        found = subprocess.run(
            ["git", *repo, "config", "--get", f"alias.{name}"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if found.returncode != 0 or not found.stdout.strip():
            return None
        commands = subprocess.run(
            ["git", *repo, "--list-cmds=main,others"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except OSError:
        return None
    if name in commands.stdout.split():
        return None
    return found.stdout.strip()


def check_fed_git(args: list[str]) -> None:
    """Raise Blocked when xargs or parallel may add destructive arguments to git.

    Their input is not known, so git must name, as written, a subcommand that stays
    harmless whatever is added to it, with no configuration given before it.
    """
    i = git_subcommand_index(args)
    configures = any(arg.startswith(("-c", "--config-env")) for arg in args[:i])
    if i >= len(args) or configures or args[i] not in FED_SAFE:
        raise Blocked("runs Git with arguments read from its input")


def check_git(args: list[str], depth: int = 0) -> None:
    """Raise Blocked when ``git`` with these arguments is destructive."""
    i = git_subcommand_index(args)
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1 :]
    if sub == "config":
        check_git_config(rest)
    alias = git_alias(args[:i], sub)
    if alias is not None:
        if depth >= MAX_ALIAS_DEPTH:
            raise Blocked("runs a Git alias the hook cannot expand")
        if alias.startswith("!"):
            check_command(" ".join([alias[1:], *rest]))
        else:
            check_git([*args[:i], *words_of(alias), *rest], depth + 1)
        return

    staged = worktree = all_paths = delete = force = hard = skip_next = False
    for token in rest:
        if skip_next:
            skip_next = False
            continue
        if is_option(token, "--no-verify"):
            raise Blocked("skips Git hooks with --no-verify")
        if token == "-S" or is_option(token, "--staged"):
            staged = True
        elif token == "-W" or is_option(token, "--worktree"):
            worktree = True
        elif is_option(token, "--delete"):
            delete = True
        elif is_option(token, "--force") or is_option(token, "--discard-changes"):
            force = True
        elif is_option(token, "--hard"):
            hard = True
        elif token == "-m":
            # For restore and checkout, -m means --merge and takes no value.
            skip_next = sub not in ("restore", "checkout")
        elif token == "-F" or (
            "=" not in token
            and (is_option(token, "--message") or is_option(token, "--file"))
        ):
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
    if sub == "switch" and force:
        raise Blocked("discards working-tree changes")
    if sub == "restore" and all_paths and not (staged and not worktree):
        raise Blocked("discards working-tree changes")
    if sub == "stash" and rest[:1] in (["clear"], ["drop"]):
        raise Blocked("deletes stashed changes")
    if sub == "update-ref":
        raise Blocked("rewrites or deletes refs with update-ref")
    if sub == "symbolic-ref" and delete:
        raise Blocked("deletes a symbolic ref")
    if sub == "reflog" and rest[:1] in (["expire"], ["delete"]):
        raise Blocked("deletes reflog entries")
    if sub == "worktree" and rest[:1] == ["remove"] and force:
        raise Blocked("discards a worktree's changes with worktree remove --force")


def removes_hooks(words: list[str]) -> bool:
    """Return whether a command runs ``pre-commit uninstall``.

    Matches pre-commit by name or path, and ``python -m pre_commit``.
    """
    name = basename(words[0]).lower()
    if name in PRE_COMMIT:
        args = words[1:]
    elif PYTHONS.fullmatch(name) and "-m" in words:
        at = words.index("-m")
        if words[at + 1 : at + 2] != ["pre_commit"]:
            return False
        args = words[at + 2 :]
    else:
        return False
    operands = [arg for arg in args if not arg.startswith("-")]
    return operands[:1] == ["uninstall"]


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
    for word in words:
        if CONFIG_ENV.match(word):
            value = word.split("=", 1)[1]
            if HOOK_CONFIG.search(value):
                raise Blocked("overrides the Git hooks configuration")
            if ALIAS_IN_TEXT.search(value):
                raise Blocked("overrides a Git alias")
            if CLEAN_CONFIG.search(value):
                raise Blocked("overrides the clean.requireForce safeguard")
    at = command_index(words)
    # Assignments before the command word, or made by export and its kin, reach Git.
    assignments = words[:at]
    if at < len(words) and basename(words[at]) in EXPORTERS:
        assignments = words
    for word in assignments:
        if SKIP_ENV.match(word):
            raise Blocked(f"skips pre-commit hooks with {word.split('=', 1)[0]}")
    if at >= len(words):
        return
    # A command word built from a substitution or variable may be git. After a
    # wrapper, where any later word is tried as the command word, only a word that
    # is nothing but an expansion counts, so that "xargs echo $(date)" passes.
    if built_at_run_time(words[at:], whole=not expand):
        raise Blocked("runs a command whose name is built when the line runs")
    nested = nested_command(words[at:])
    if is_git(words[at]):
        check_git(words[at + 1 :])
    elif nested is not None:
        check_command(nested)
    elif removes_hooks(words[at:]):
        raise Blocked("removes the Git hooks with pre-commit uninstall")
    elif expand and basename(words[at]) in WRAPPERS:
        inner = unwrap(words[at:])
        if inner and built_at_run_time(inner):
            raise Blocked("runs a command whose name is built when the line runs")
        feeds = basename(words[at]) in ARG_FEEDERS
        for j in range(at + 1, len(words)):
            if feeds and is_git(words[j]):
                check_fed_git(words[j + 1 :])
            if any(char.isspace() for char in words[j]):
                check_command(words[j])
            else:
                check_words(words[j:], expand=False)


def runs_stdin(words: list[str]) -> bool:
    """Return whether a command may run what it reads on standard input as commands.

    True for any command that names a shell, as in "sudo bash -s", and for a wrapper
    whose options leave the command it runs unknown, as in "sudo -s".
    """
    if any(basename(word) in STDIN_RUNNERS for word in words):
        return True
    at = command_index(words)
    return at < len(words) and unwrap(words[at:]) is None


def without_redirects(words: list[str]) -> list[str]:
    """Skip redirections and their targets even between command arguments."""
    args, i = [], 0
    while i < len(words):
        if REDIRECT_WITH_TARGET.match(words[i]):
            i += 2
            continue
        if not REDIRECT.match(words[i]):
            args.append(words[i])
        i += 1
    return args


def printed_text(words: list[str]) -> list[str]:
    r"""Return text a command may print from its arguments, as echo and printf do.

    Gives the arguments joined and one by one, with escapes such as "\n" decoded, and
    for printf its format with "%s" and "%b" replaced by the arguments after it.
    """
    at = command_index(words)
    args = without_redirects(words[at + 1 :])
    texts = [" ".join(args), *args]
    if at < len(words) and basename(words[at]) == "printf" and args:
        values = iter(args[1:])
        texts.append(PRINTF_STRING.sub(lambda _: next(values, ""), args[0]))
    return [decode_ansi_c(text) for text in texts]


def check_command(line: str) -> None:
    """Check every simple command of a shell line.

    Here-documents, here-strings and output piped on are data, unless a shell reads
    them and runs them as commands: then their literal text is checked as commands,
    as in "bash <<< 'git push'" or "printf 'git push' | bash".
    """
    upstream: list[str] = []
    for command in split_commands(line):
        words = words_of(command.text)
        if words:
            check_words(words)
            # Keep the original check too: quoted arguments can look like
            # redirections once shlex removes their quotes.
            argv = without_redirects(words)
            if argv != words:
                check_words(argv)
        stdin = here_strings(words) + ([command.heredoc] if command.heredoc else [])
        if words and runs_stdin(words):
            for text in stdin + upstream:
                check_command(text)
        if command.flows:
            upstream += stdin + (printed_text(words) if words else [])
        else:
            upstream = []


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
