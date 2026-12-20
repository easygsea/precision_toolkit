"""Git safety policy: block destructive commands and hook bypasses.

Only a human outside the agent may force-push, discard work, delete branches,
stashes or reflog entries, or skip or remove Git hooks.
"""

from __future__ import annotations

import posixpath
import re

from shell_words import basename, nested_command, split_commands, unwrap

GIT_VALUE_OPTIONS = {"-C", "--git-dir", "--work-tree", "--namespace", "--attr-source"}
GUARDED_CONFIG = re.compile(
    r"core\.hookspath|include\.path|includeif\..*\.path|alias\..*|clean\.requireforce",
    re.IGNORECASE,
)
PUSH_CONFIG = re.compile(r"remote\..+\.(push|mirror)", re.IGNORECASE)
CONFIG_ENV = re.compile(r"^GIT_CONFIG_(PARAMETERS|KEY_[0-9]+)=")
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "-l", "--list"}
SKIP_ENV = re.compile(r"^(SKIP|PRE_COMMIT_ALLOW_NO_CONFIG)=\S")
DOCUMENTED_SKIP = "SKIP=nextflow-lint"
EXPORTERS = {"export", "declare", "typeset", "setenv"}
PUSHES = {"send-pack", "http-push"}
UNSAFE_PUSH_OPTIONS = (
    "--force",
    "--force-with-lease",
    "--delete",
    "--mirror",
    "--prune",
)
PUSHES_WITH = {"subtree": "push", "lfs": "push", "svn": "dcommit", "p4": "submit"}
PRE_COMMIT = {"pre-commit", "pre-commit.exe"}
PYTHON = re.compile(r"python[0-9.]*(\.exe)?")
SCRIPT_SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}


class Blocked(Exception):
    """A command the user has prevented; the message says what it does."""


def is_option(token: str, option: str) -> bool:
    """Return whether ``token`` is the long ``option`` or a prefix Git takes for it."""
    name = token.split("=", 1)[0]
    return name not in ("-", "--") and name.startswith("--") and option.startswith(name)


def short_flag(token: str, flag: str, stop: str = "") -> bool:
    """Return whether a cluster such as ``-xfd`` has ``flag`` before any ``stop``."""
    if not token.startswith("-") or token[1:2] in ("", "-"):
        return False
    letters = re.split(f"[{re.escape(stop)}]", token[1:])[0] if stop else token[1:]
    return flag in letters


def unstages_only(args: list[str]) -> bool:
    """Return whether git restore with these arguments updates only the index."""
    staged = any(is_option(a, "--staged") or short_flag(a, "S", "s") for a in args)
    worktree = any(is_option(a, "--worktree") or short_flag(a, "W", "s") for a in args)
    return staged and not worktree


def whole_tree(token: str) -> bool:
    """Return whether a pathspec such as ``.``, ``:/`` or ``:(top)*`` selects all."""
    path = re.sub(r"^:(\([^)]*\)|/)?", "", token)
    return posixpath.normpath(path or ".") in (".", "*", "**")


def check_config(entry: str) -> None:
    """Raise Blocked when a ``-c key=value`` entry sets guarded configuration."""
    key = entry.partition("=")[0].strip()
    if GUARDED_CONFIG.fullmatch(key):
        raise Blocked("overrides Git hooks, alias or clean configuration")
    if PUSH_CONFIG.fullmatch(key):
        raise Blocked("overrides push refspecs or mirroring, which can overwrite refs")


def check_git(args: list[str]) -> None:
    """Raise Blocked when ``git`` with these arguments is destructive."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("-c", "--config-env"):
            check_config(args[i + 1] if i + 1 < len(args) else "")
            i += 1
        elif args[i].startswith(("-c", "--config-env=")):
            check_config(args[i].split("=", 1)[-1] if "--" in args[i] else args[i][2:])
        elif args[i] in GIT_VALUE_OPTIONS:
            i += 1
        i += 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1 :]
    if sub == "config" and any(GUARDED_CONFIG.fullmatch(arg) for arg in rest):
        reads = rest[0] in ("get", "list") or CONFIG_READS.intersection(rest)
        if not reads and len(rest) > 1:
            raise Blocked("changes Git hooks, alias or clean configuration")
    if sub == "config" and any(PUSH_CONFIG.fullmatch(arg) for arg in rest):
        reads = rest[0] in ("get", "list") or CONFIG_READS.intersection(rest)
        if not reads and len(rest) > 1:
            raise Blocked(
                "changes push refspecs or mirroring, which can overwrite refs"
            )
    if sub == "remote" and any(is_option(arg, "--mirror") for arg in rest):
        raise Blocked("configures a mirror remote, which can overwrite or delete refs")

    delete = force = hard = all_paths = False
    tokens = iter(rest)
    for token in tokens:
        if is_option(token, "--no-verify"):
            raise Blocked("skips Git hooks with --no-verify")
        if sub == "push":
            if (
                any(is_option(token, option) for option in UNSAFE_PUSH_OPTIONS)
                or short_flag(token, "f", "or")
                or short_flag(token, "d", "or")
                or token.startswith(("+", ":"))
            ):
                raise Blocked("can overwrite or delete remote refs")
            continue
        if sub == "commit" and short_flag(token, "n", "mFCctuS"):
            raise Blocked("skips Git hooks with -n")
        short = token in ("-m", "-F") and sub not in ("restore", "checkout")
        long = is_option(token, "--message") or is_option(token, "--file")
        if short or (long and "=" not in token):
            next(tokens, None)
        delete = delete or is_option(token, "--delete") or short_flag(token, "d")
        force = force or short_flag(token, "f") or is_option(token, "--force")
        force = force or is_option(token, "--discard-changes")
        hard = hard or is_option(token, "--hard")
        all_paths = all_paths or whole_tree(token) or short_flag(token, "a")
        all_paths = all_paths or is_option(token, "--all")
        all_paths = all_paths or is_option(token, "--pathspec-from-file")
        if short_flag(token, "D"):
            delete = force = True

    if sub in PUSHES or (sub in PUSHES_WITH and PUSHES_WITH[sub] in rest):
        raise Blocked("pushes to a remote")
    restores = all_paths and not unstages_only(rest)
    resets = "--reset" in rest and "-u" in rest
    rules = {
        "reset": (hard, "discards changes with reset --hard"),
        "clean": (force, "deletes untracked files"),
        "branch": (delete and force, "force-deletes a branch"),
        "checkout": (all_paths or force, "discards working-tree changes"),
        "switch": (force, "discards working-tree changes"),
        "restore": (restores, "discards working-tree changes"),
        "checkout-index": (all_paths and force, "overwrites working-tree changes"),
        "read-tree": (resets, "discards working-tree changes"),
        "stash": (rest[:1] in (["clear"], ["drop"]), "deletes stashed changes"),
        "filter-branch": (True, "rewrites history"),
        "update-ref": (True, "rewrites or deletes refs"),
        "symbolic-ref": (delete, "deletes a symbolic ref"),
        "reflog": (rest[:1] in (["expire"], ["delete"]), "deletes reflog entries"),
        "worktree": (rest[:1] == ["remove"] and force, "discards a worktree's changes"),
    }
    blocked, reason = rules.get(sub, (False, ""))
    if blocked:
        raise Blocked(reason)


def runs_check(cmd: list[str]) -> bool:
    """Return whether a command runs src/check.sh, directly or through a shell."""
    words = iter(cmd)
    script = next(words, "")
    if basename(script) in SCRIPT_SHELLS:
        script = next((w for w in words if not re.fullmatch(r"-[euxv]+", w)), "")
        if script == "--":
            script = next(words, "")
    return basename(script) == "check.sh"


def check_words(words: list[str]) -> None:
    """Check the words of one simple command."""
    cmd = unwrap(words)
    exported = bool(cmd) and basename(cmd[0]) in EXPORTERS
    assignments = words if exported else words[: len(words) - len(cmd)]
    for word in assignments:
        if CONFIG_ENV.match(word) and GUARDED_CONFIG.search(word):
            raise Blocked("overrides Git hooks, alias or clean configuration")
        if CONFIG_ENV.match(word) and PUSH_CONFIG.search(word):
            raise Blocked(
                "overrides push refspecs or mirroring, which can overwrite refs"
            )
        if SKIP_ENV.match(word) and not (word == DOCUMENTED_SKIP and runs_check(cmd)):
            raise Blocked(f"skips pre-commit hooks with {word.split('=')[0]}")
    if not cmd:
        return
    name = basename(cmd[0]).lower()
    if cmd[1:2] == ["="]:
        check_words(cmd[2:])
    elif "$" in name:
        raise Blocked("runs a command whose name is built when the line runs")
    elif name in ("git", "git.exe"):
        check_git(cmd[1:])
    elif (nested := nested_command(cmd)) is not None:
        for command in split_commands(nested):
            check_words(command.words)
    elif name in PRE_COMMIT or (PYTHON.fullmatch(name) and "pre_commit" in cmd):
        args = cmd[cmd.index("pre_commit") + 1 :] if "pre_commit" in cmd else cmd[1:]
        if [arg for arg in args if not arg.startswith("-")][:1] == ["uninstall"]:
            raise Blocked("removes the Git hooks with pre-commit uninstall")
