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
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shell_words import (
    OPAQUE_WRAPPERS,
    REDIRECT,
    REDIRECT_WITH_TARGET,
    SHELLS,
    basename,
    built_at_run_time,
    command_index,
    decode_ansi_c,
    deny,
    git_pathspec_path,
    here_strings,
    nested_command,
    read_payload,
    reads_pathspec_file,
    split_commands,
    tool_name,
    unstages_only,
    unwrap,
    words_of,
)

# Global options of git that take a value as the next word.
GIT_VALUE_OPTIONS = {
    "-C",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--attr-source",
}
# Global options of git that take no value, or only one attached with "=". Git matches
# global options exactly, so any other option before the subcommand is unknown.
GIT_FLAG_OPTIONS = {
    "-p", "--paginate", "-P", "--no-pager", "--bare", "--no-replace-objects",
    "--no-lazy-fetch", "--no-optional-locks", "--no-advice", "--literal-pathspecs",
    "--glob-pathspecs", "--noglob-pathspecs", "--icase-pathspecs", "--html-path",
    "--man-path", "--info-path", "--exec-path", "-v", "--version", "-h", "--help",
}  # fmt: skip
GIT_ATTACHED_OPTIONS = (
    "--git-dir=", "--work-tree=", "--namespace=", "--exec-path=", "--attr-source=",
    "--super-prefix=", "--list-cmds=",
)  # fmt: skip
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
# Configuration whose value is a program or shell command that Git runs.
COMMAND_CONFIG = re.compile(
    r"core\.(sshcommand|fsmonitor|pager|editor|askpass|gitproxy"
    r"|alternaterefscommand)|sequence\.editor|diff\.external"
    r"|diff\..+\.(command|textconv)|merge\..+\.driver"
    r"|filter\..+\.(clean|smudge|process)|pager\..+|credential\.(.+\.)?helper"
    r"|gpg\.(.+\.)?program|remote\..+\.(uploadpack|receivepack|vcs)"
    r"|uploadpack\.packobjectshook|interactive\.difffilter|(diff|merge)tool\..+\.cmd"
    r"|web\.browser|browser\..+\.cmd|man\..+\.cmd"
    r"|sendemail\.(.+\.)?(tocmd|cccmd|sendmailcmd|smtpserver)",
    re.IGNORECASE,
)
# Environment variables whose value is a program or shell command that Git runs.
COMMAND_ENV = re.compile(
    r"^(GIT_SSH|GIT_SSH_COMMAND|GIT_PAGER|GIT_EDITOR|GIT_SEQUENCE_EDITOR"
    r"|GIT_EXTERNAL_DIFF|GIT_ASKPASS|GIT_PROXY_COMMAND|PAGER|EDITOR|VISUAL)="
)
# Environment variables that point Git at configuration files the hook does not see,
# which may set core.hooksPath or an alias.
CONFIG_FILE_ENV = re.compile(
    r"^(GIT_CONFIG_GLOBAL|GIT_CONFIG_SYSTEM|GIT_CONFIG|HOME|XDG_CONFIG_HOME)="
)
# Environment variables that point Git at another repository, whose aliases the
# hook does not look up.
REPO_ENV = re.compile(r"^(GIT_DIR|GIT_COMMON_DIR|GIT_WORK_TREE)=")
# Commands that change the working directory, after which a Git alias may come from
# another repository.
CHANGES_DIRECTORY = {
    "cd", "pushd", "popd", "chdir", "set-location", "sl", "push-location",
    "pop-location",
}  # fmt: skip
# Environment variables that set configuration for every Git command that sees them.
CONFIG_ENV = re.compile(r"^GIT_CONFIG_(PARAMETERS|KEY_[0-9]+)=")
# Environment variables that make pre-commit skip some or all of its hooks.
SKIP_ENV = re.compile(r"^(SKIP|PRE_COMMIT_ALLOW_NO_CONFIG)=\S")
# The skip README.md documents for src/check.sh when Nextflow is not installed.
DOCUMENTED_SKIP = "SKIP=nextflow-lint"
CHECK_SCRIPT = "check.sh"
# Options of Git subcommands whose value is a shell command Git runs: the long
# options, and the short option letter with the letters that end its cluster.
COMMAND_OPTIONS: dict[str, tuple[tuple[str, ...], str, str]] = {
    "rebase": (("--exec",), "x", "sXCS"),
    "difftool": (("--extcmd",), "x", "t"),
    "archive": (("--exec",), "", ""),
    "clone": (("--upload-pack",), "u", "objc"),
    "fetch": (("--upload-pack",), "", ""),
    "pull": (("--upload-pack",), "", ""),
    "ls-remote": (("--upload-pack",), "", ""),
    "send-email": (("--to-cmd", "--cc-cmd", "--sendmail-cmd", "--smtp-server"), "", ""),
}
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
    "arch",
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
} | OPAQUE_WRAPPERS

# Git subcommands that write to a remote, and those that do given an action word
# anywhere among their arguments, since some take options before it.
PUSHES = {"push", "send-pack", "http-push"}
PUSHES_WITH = {"subtree": "push", "lfs": "push", "svn": "dcommit", "p4": "submit"}
# Words that end a group, loop or conditional: piped on, they pass on the output of
# the commands inside it.
GROUP_CLOSERS = {"}", "done", "fi", "esac"}

# Names of pre-commit, and the interpreters that run it as "python -m pre_commit".
PRE_COMMIT = {"pre-commit", "pre-commit.exe"}
PYTHONS = re.compile(r"python[0-9.]*(\.exe)?", re.IGNORECASE)

# Programs that run the commands they read on standard input.
STDIN_RUNNERS = SHELLS | {"pwsh", "powershell", "powershell.exe"}
PRINTF_STRING = re.compile(r"%[sb]")


class Blocked(Exception):
    """A command the user has prevented; the message says what it does."""


# All Git subprocesses of one run share this budget, which stays under the 10 seconds
# git-safety.json allows the hook, so the hook answers before the host stops it.
GIT_SECONDS = 7.0
GIT_DEADLINE = time.monotonic() + GIT_SECONDS


def run_git(args: list[str], cwd: str | None) -> subprocess.CompletedProcess[str]:
    """Run Git within the shared budget; raise Blocked once the budget is spent."""
    remaining = GIT_DEADLINE - time.monotonic()
    try:
        if remaining <= 0:
            raise subprocess.TimeoutExpired(args, GIT_SECONDS)
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            timeout=remaining,
            check=False,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        raise Blocked(
            "runs a Git command the hook could not check, as Git did not answer in time"
        ) from None


class Context:
    """What the hook knows about where the line's Git commands run.

    Attributes:
        cwd: the directory the payload says the command runs in, or "" for the hook's
            own directory.
        moved: whether an earlier command on the line changed directory or pointed
            Git at another repository, so that an alias may come from elsewhere.
    """

    cwd = ""
    moved = False
    # Git's built-in and installed command names, read once per run.
    commands: frozenset[str] | None = None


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


def check_config(entry: str, from_env: bool = False) -> None:
    """Raise Blocked when a ``-c`` or ``--config-env`` entry sets guarded config.

    A key whose value is a command has that command checked, or is blocked when the
    value comes from an environment variable (``from_env``) the hook cannot read.
    """
    key, _, value = entry.partition("=")
    what = guarded_config(key)
    if what:
        raise Blocked(f"overrides {what}")
    if COMMAND_CONFIG.fullmatch(key.strip()):
        if from_env:
            raise Blocked("sets a Git option that runs a program from the environment")
        check_command(value.removeprefix("!"))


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


def check_git_config_commands(args: list[str]) -> None:
    """Check the commands ``git config`` sets as values of command-running keys."""
    for k, arg in enumerate(args):
        if COMMAND_CONFIG.fullmatch(arg):
            for value in args[k + 1 :]:
                if not value.startswith("-"):
                    check_command(value.removeprefix("!"))


def git_subcommand_index(args: list[str]) -> int:
    """Return the index of git's subcommand after its global options.

    Checks each ``-c`` and ``--config-env`` entry on the way. Returns ``len(args)``
    when there is no subcommand.
    """
    i = 0
    while i < len(args):
        if args[i] in ("-c", "--config-env"):
            entry = args[i + 1] if i + 1 < len(args) else ""
            check_config(entry, from_env=args[i] == "--config-env")
            i += 2
        elif args[i].startswith("--config-env="):
            check_config(args[i][len("--config-env=") :], from_env=True)
            i += 1
        elif args[i].startswith("-c"):
            check_config(args[i][2:])
            i += 1
        elif args[i] in GIT_VALUE_OPTIONS:
            i += 2
        elif args[i] in GIT_FLAG_OPTIONS or args[i].startswith(GIT_ATTACHED_OPTIONS):
            i += 1
        elif args[i].startswith("-"):
            raise Blocked(
                f"passes Git a global option the hook does not know: {args[i]}"
            )
        else:
            break
    return min(i, len(args))


def git_alias(global_args: list[str], name: str) -> str | None:
    """Return what the Git alias ``name`` expands to, or None when Git runs no alias.

    Git runs a built-in or installed command of that name in preference to an alias,
    so an alias that shares such a name is ignored here as well. Aliases are looked
    up from the directory the payload names. After the line changes directory or
    points Git at another repository, the alias may come from a repository the hook
    cannot tell, so any name that is not a Git command is blocked.
    """
    if not ALIAS_NAME.fullmatch(name):
        return None
    repo: list[str] = []
    for k, arg in enumerate(global_args):
        if arg in ("-C", "--git-dir", "--work-tree") and k + 1 < len(global_args):
            repo += [arg, global_args[k + 1]]
        elif arg.startswith(("--git-dir=", "--work-tree=")):
            repo.append(arg)
    cwd = Context.cwd if Context.cwd and Path(Context.cwd).is_dir() else None
    try:
        if Context.commands is None:
            listed = run_git(["--list-cmds=main,others"], cwd)
            Context.commands = frozenset(listed.stdout.split())
        if name in Context.commands:
            return None
        if Context.moved:
            raise Blocked(
                f"runs '{name}', which may be a Git alias of a repository the hook "
                "cannot tell after the line changes directory"
            )
        found = run_git([*repo, "config", "--get", f"alias.{name}"], cwd)
    except OSError:
        return None
    if found.returncode != 0 or not found.stdout.strip():
        return None
    return found.stdout.strip()


def option_values(
    args: list[str], long_options: tuple[str, ...], letter: str, stop: str
) -> list[str]:
    """Return the values given to any of these options, separate or attached.

    Args:
        args: the subcommand's arguments.
        long_options: long options, which Git also takes as unambiguous prefixes.
        letter: the short option, or "" for none.
        stop: short option letters that take a value, ending a cluster.
    """
    values, i = [], 0
    while i < len(args):
        token = args[i]
        after = args[i + 1] if i + 1 < len(args) else ""
        if token == "--":
            break
        if token.startswith("--"):
            name, eq, value = token.partition("=")
            if any(is_option(name, option) for option in long_options):
                values.append(value if eq else after)
                i += 0 if eq else 1
        elif letter and token.startswith("-") and len(token) > 1:
            for k, char in enumerate(token[1:], 1):
                if char == letter:
                    values.append(token[k + 1 :] or after)
                    i += 0 if token[k + 1 :] else 1
                    break
                if char in stop:
                    break
        i += 1
    return values


def check_argv(words: list[str]) -> None:
    """Check a command Git runs through the shell: one word is a line, more an argv."""
    if len(words) == 1:
        check_command(words[0])
    elif words:
        check_words(words)


def check_commands_git_runs(sub: str, rest: list[str]) -> None:
    """Check the shell commands a Git subcommand is given to run."""
    if sub in COMMAND_OPTIONS:
        for value in option_values(rest, *COMMAND_OPTIONS[sub]):
            check_command(value)
    if sub == "clone":
        for entry in option_values(rest, ("--config",), "c", "obju"):
            check_config(entry)
    if sub == "submodule":
        words = [word for word in rest if word not in ("-q", "--quiet")]
        if words[:1] == ["foreach"]:
            check_argv([w for w in words[1:] if w not in ("--recursive", "--")])
    if sub == "bisect" and rest[:1] == ["run"]:
        check_argv(rest[1:])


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
        check_git_config_commands(rest)
    check_commands_git_runs(sub, rest)
    alias = git_alias(args[:i], sub)
    if alias is not None:
        if depth >= MAX_ALIAS_DEPTH:
            raise Blocked("runs a Git alias the hook cannot expand")
        if alias.startswith("!"):
            check_command(" ".join([alias[1:], *rest]))
        else:
            check_git([*args[:i], *words_of(alias), *rest], depth + 1)
        return

    all_paths = sub in ("checkout", "restore") and reads_pathspec_file(rest)
    delete = force = hard = reset = skip_next = update = False
    for token in rest:
        if skip_next:
            skip_next = False
            continue
        if is_option(token, "--no-verify"):
            raise Blocked("skips Git hooks with --no-verify")
        if is_option(token, "--delete"):
            delete = True
        elif is_option(token, "--force") or is_option(token, "--discard-changes"):
            force = True
        elif is_option(token, "--hard"):
            hard = True
        elif is_option(token, "--reset"):
            reset = True
        elif token == "-m":
            # For restore and checkout, -m means --merge and takes no value.
            skip_next = sub not in ("restore", "checkout")
        elif token == "-F" or (
            "=" not in token
            and (is_option(token, "--message") or is_option(token, "--file"))
        ):
            skip_next = True
        if sub in ("checkout", "restore", "checkout-index"):
            all_paths = all_paths or git_pathspec_path(token) == "."
        if sub == "checkout-index":
            all_paths = all_paths or (
                is_option(token, "--all")
                or is_option(token, "--stdin")
                or short_flags_include(token, "a")
            )
        update = update or short_flags_include(token, "u")
        if sub == "commit" and short_flags_include(token, "n", "mFCctuS"):
            raise Blocked("skips Git hooks with -n")
        force = force or short_flags_include(token, "f")
        delete = delete or short_flags_include(token, "d")
        if short_flags_include(token, "D"):
            delete = force = True

    if sub in PUSHES or (sub in PUSHES_WITH and PUSHES_WITH[sub] in rest):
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
    if sub == "checkout-index" and all_paths and force:
        raise Blocked("overwrites working-tree changes with checkout-index --force")
    if sub == "read-tree" and reset and update:
        raise Blocked("discards working-tree changes with read-tree --reset -u")
    if sub == "restore" and all_paths and not unstages_only(rest):
        raise Blocked("discards working-tree changes")
    if sub == "stash" and rest[:1] in (["clear"], ["drop"]):
        raise Blocked("deletes stashed changes")
    if sub == "filter-branch":
        raise Blocked("rewrites history with filter-branch")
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
            if COMMAND_CONFIG.search(value):
                raise Blocked("overrides a Git option that runs a program")
    at = command_index(words)
    # Assignments before the command word, or made by export and its kin, reach Git.
    assignments = words[:at]
    exported = at < len(words) and basename(words[at]) in EXPORTERS
    if exported:
        assignments = words
    runs_check_script = at < len(words) and basename(words[at]) == CHECK_SCRIPT
    for word in assignments:
        name, _, value = word.partition("=")
        if SKIP_ENV.match(word) and not (runs_check_script and word == DOCUMENTED_SKIP):
            raise Blocked(f"skips pre-commit hooks with {name}")
        if CONFIG_FILE_ENV.match(word):
            raise Blocked(f"points Git at other configuration with {name}")
        if COMMAND_ENV.match(word):
            check_command(value)
        if REPO_ENV.match(word):
            Context.moved = True
    if at >= len(words):
        return
    if basename(words[at]).lower() in CHANGES_DIRECTORY:
        Context.moved = True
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

    A group, subshell, loop or conditional piped on passes on what any command in it
    prints. The hook does not track where each one starts, so it takes everything
    printed earlier on the line.
    """
    upstream: list[str] = []
    earlier: list[str] = []
    for command in split_commands(line):
        words = words_of(command.text)
        argv = without_redirects(words)
        if not argv or (len(argv) == 1 and argv[0] in GROUP_CLOSERS):
            # Nothing of its own: an empty record left by a newline after "|", or by
            # a subshell's ")", or the word that closes a group.
            if command.flows:
                upstream += earlier + ([command.heredoc] if command.heredoc else [])
            continue
        check_words(words)
        # Keep the original check too: quoted arguments can look like
        # redirections once shlex removes their quotes.
        if argv != words:
            check_words(argv)
        stdin = here_strings(words) + ([command.heredoc] if command.heredoc else [])
        if runs_stdin(words):
            for text in stdin + upstream:
                check_command(text)
        output = stdin + printed_text(words)
        earlier += upstream + output
        if command.flows:
            upstream += output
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
    cwd = payload.get("cwd")
    Context.cwd = cwd if isinstance(cwd, str) else ""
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
