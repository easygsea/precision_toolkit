"""Copilot hook that keeps agents from changing protected CI files.

Reads a ``preToolUse`` or ``PreToolUse`` payload on standard input and prints a JSON
denial when an edit targets a protected path, or a shell command may modify one.
Prints nothing to allow the request. Run through ``protect-ci.sh``, which denies when
Python cannot run this script.
"""

from __future__ import annotations

import os
import posixpath
import re
import sys
from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shell_words import (
    REDIRECT,
    REDIRECT_WITH_TARGET,
    basename,
    built_at_run_time,
    command_index,
    deny,
    git_pathspec_path,
    nested_command,
    read_payload,
    reads_pathspec_file,
    split_commands,
    tool_name,
    unstages_only,
    unwrap,
    words_of,
)

# Protected paths (the CODEOWNERS entries), matched as whole path components so a
# directory is protected with or without a trailing slash.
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
    # Not code-owned, but removing a Git hook skips every check it runs, and the
    # repository configuration and info directory can point Git at other hooks.
    ".git/hooks",
    ".git/config",
    ".git/info",
)
# The repository root, three levels above this script.
REPO_ROOT = Path(__file__).resolve().parents[3].as_posix()
PROTECTED_PATTERN = (
    r"(^|[^A-Za-z0-9_.-])("
    + "|".join(re.escape(path) for path in PROTECTED_PATHS)
    + r")($|[^A-Za-z0-9_.-])"
)
# Directories that contain protected paths, named themselves or by a glob.
ANCESTOR_PATTERN = (
    r"(^|[^A-Za-z0-9_.-])(\.github|\.git|src|deployment)/?\*?($|[^A-Za-z0-9_./*-])"
)
# Removes the last "dir/../", so the path that follows it is checked as written.
DOTDOT = re.compile(
    r"(.*[^A-Za-z0-9_.-]|)([A-Za-z0-9_-][A-Za-z0-9_.-]*|\.[A-Za-z0-9_-][A-Za-z0-9_.-]*)"
    r"/\.\./(.*)$",
    re.DOTALL,
)
GLOB_CHARS = re.compile(r"[*?\[]")
BRACE = re.compile(r"\{[^}]*,[^}]*\}")

READERS = {
    "cat", "head", "tail", "more", "grep", "egrep", "fgrep", "wc", "diff", "cmp",
    "ls", "stat", "file", "nl", "od", "hexdump", "md5", "md5sum", "shasum",
    "sha1sum", "sha256sum", "readlink", "realpath", "basename", "dirname", "test",
    "[", "[[", "]]", "}", "fi", "done", "true", "false", "echo", "printf", "cd",
    "pwd", "which", "type", "shellcheck", "actionlint", "yamllint", "jq", "cut",
    "column",
    # PowerShell cmdlets that only read; the tool's commands match case-insensitively.
    "get-content", "gc", "select-string", "sls", "get-childitem", "gci", "dir",
    "get-item", "gi", "test-path", "resolve-path", "get-filehash", "measure-object",
    "select-object", "where-object", "sort-object", "format-list", "format-table",
    "out-string", "write-output", "write-host", "get-location", "set-location",
}  # fmt: skip
DESTRUCTIVE = {
    "rm", "rmdir", "unlink", "mv", "cp", "rsync", "chmod", "chown", "chgrp",
    "ln", "truncate", "shred", "install", "dd", "tar", "unzip", "patch", "tee",
    "touch", "sed", "awk", "perl", "xargs", "parallel", "pwsh", "powershell",
    "powershell.exe",
    # Tools that delete or move to the Trash, and package runners that run any tool.
    "trash", "trash-put", "trash-rm", "gio", "rimraf", "del", "srm", "wipe", "ditto",
    "osascript", "npx", "pnpx", "bunx",
}  # fmt: skip
# Package managers whose subcommand runs any tool.
PACKAGE_RUNNERS = {"npm": "exec", "pnpm": "dlx", "yarn": "dlx", "bun": "x"}
GIT_READS = {
    "status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree",
    "cat-file", "rev-parse", "shortlog", "describe",
}  # fmt: skip
GIT_WRITES = {
    "rm",
    "mv",
    "checkout",
    "restore",
    "clean",
    "reset",
    "stash",
    "apply",
    "am",
}
# git apply options that only report on a patch, unless --apply is also given, and git
# am options that apply no patch.
GIT_APPLY_REPORTS = {"--check", "--stat", "--numstat", "--summary"}
GIT_AM_SAFE = {"--abort", "--quit", "--show-current-patch"}
# Archivers that extract the members an archive names, below a destination directory.
TARS = {"tar", "gtar", "bsdtar"}
SEVEN_ZIPS = {"7z", "7za", "7zz"}
# unzip options that list, test or print members instead of extracting them.
UNZIP_READ_LETTERS = set("clptvzZ")
# Extractors that write absolute member names as they are, anywhere on disk, with the
# short option letter and the long option that select extraction.
ABSOLUTE_EXTRACTORS = {"cpio": ("i", "--extract"), "pax": ("r", "")}
SHORT_CLUSTER = re.compile(r"^-[A-Za-z]+$")
# Options of xargs and parallel that take the next word as their value.
FEEDER_VALUE_OPTIONS = {
    "-a", "-d", "-E", "-I", "-j", "-L", "-n", "-P", "-s", "-S", "--arg-file",
    "--delimiter", "--jobs", "--max-args", "--max-procs", "--sshlogin",
}  # fmt: skip
FIND_RUNNERS = {"-exec", "-execdir", "-ok", "-okdir"}
GIT_VALUE_OPTIONS = {
    "-C",
    "-c",
    "--config-env",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--attr-source",
}
# find actions that delete files, run commands or write files; without one find only
# lists.
FIND_ACTIONS = {
    "-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0",
    "-fprintf", "-fls",
}  # fmt: skip
# Commands whose output may list files of the repository. Given no path they list the
# working directory; rg, grep and fd take a pattern first.
LISTERS = {
    "ls", "find", "fd", "fdfind", "tree", "du", "pwd", "realpath", "readlink",
    "get-childitem", "gci", "dir", "get-location",
}  # fmt: skip
PATTERN_LISTERS = {"rg", "grep", "egrep", "fgrep", "fd", "fdfind"}
# git subcommands that print repository paths, of the whole tree unless given paths
# after "--".
GIT_LISTERS = {
    "ls-files", "ls-tree", "grep", "diff", "status", "show", "log", "whatchanged",
    "diff-tree", "diff-index", "diff-files", "rev-parse", "worktree",
}  # fmt: skip
# Variables that hold the working or home directory.
DIRECTORY_VARIABLE = re.compile(r"^\$\{?(PWD|OLDPWD|HOME)\}?/?$")
# Options that make git write a file (--output) or run another program (configuration
# set with -c, separate or attached, an external diff, or a pager given to git grep).
GIT_OPTIONS_THAT_WRITE = (
    "-c*", "--config-env", "--config-env=*", "--output", "--output=*", "--ext-diff",
    "-O*", "--open-files-in-pager*",
)  # fmt: skip
# Options that make an otherwise read-only command write a file or run a program.
READER_OPTIONS_THAT_WRITE = (
    "tree:-o*", "tree:-[!-]*o*", "less:-[oO]*", "less:-[!-]*[oO]*",
    "less:--log-file*", "less:--LOG-FILE*", "rg:--pre", "rg:--pre=*",
)  # fmt: skip
XXD_VALUE_OPTIONS = {
    "-c", "-cols", "-g", "-groupsize", "-l", "-len", "-n", "-name", "-o", "-offset",
    "-s", "-seek",
}  # fmt: skip
UV_RUN_VALUE_OPTIONS = {
    "--with", "--with-editable", "--with-requirements", "--group", "--only-group",
    "--no-group", "--extra", "--package", "--python", "-p", "--directory",
    "--project", "--env-file", "--index",
}  # fmt: skip
STDIN_RUNNERS = (
    "bash", "sh", "zsh", "dash", "ksh", "python", "python3", "python3.*", "ruby",
    "node", "source", ".",
)  # fmt: skip
INTERPRETERS = ("python", "python3", "python3.*", "bash", "sh", "zsh", "dash")
CODE_RUNNERS = ("python", "python3", "python3.*", "ruby", "node")
# Commands that change the working directory, and those that return to an earlier one.
CHANGES_DIRECTORY = {"cd", "pushd", "chdir", "set-location", "sl", "push-location"}
RETURNS_DIRECTORY = {"popd", "pop-location"}
# Keep both outcomes of a directory change when control flow may skip it.
BRANCHING = re.compile(r"&&|\|\||\b(?:if|then|elif|else|while|until|for|do|case)\b")
MAX_DIRECTORIES = 32
# A directory the hook cannot work out before the command runs.
UNKNOWN_DIRECTORY = re.compile(r"^(-|~.*)$|[$`(]")
# An output redirection, with its target when attached, as in ">out" or "2>>log".
OUTPUT_REDIRECT = re.compile(r"^([0-9]*(?:&>>?|>>|>\||>&|>))(.*)$", re.DOTALL)
# A redirection target the hook cannot work out before the command runs.
UNKNOWN_TARGET = re.compile(r"^$|^~|[$`]")

WRITES = "command writes to protected CI files. CI changes must be made by a human."
MODIFIES = (
    "command may modify protected CI files. Only reading or running them is allowed;"
    " CI changes must be made by a human."
)
MODIFIES_ANCESTOR = (
    "command may modify a directory that holds protected CI files. CI changes must"
    " be made by a human."
)
BUILT_AT_RUN_TIME = (
    "command near protected CI files runs a command whose name is built when the"
    " line runs, from a substitution or variable. Name the command; CI changes must"
    " be made by a human."
)
WRAPPED = (
    "command runs another command through a wrapper whose options the hook does not"
    " know, near protected CI files. Run it without the wrapper; CI changes must be"
    " made by a human."
)
UNNAMED_WRITES = (
    "command writes the files a patch or archive names, into a directory that holds"
    " protected CI files or one the hook cannot work out. Extract or apply outside"
    " the repository, or edit the files directly; CI changes must be made by a human."
)
DATA_FLOW = (
    "command receives protected CI paths through a pipe or command substitution and"
    " may modify them. Run it without the pipe or substitution; CI changes must be"
    " made by a human."
)


def option_value(word: str) -> str:
    """Extract an attached --option=value argument, leaving other words intact."""
    return word.split("=", 1)[-1] if word.startswith("-") else word


class Checker:
    """Checks one request.

    Paths and command names match in any letter case: the default file systems of
    macOS and Windows, and PowerShell, resolve every case to the same file.
    """

    def __init__(self, tool: str, start: str = "") -> None:
        """Set up matching for ``tool``, run from the directory ``start``.

        An empty ``start`` means the repository root.
        """
        self.powershell = tool == "powershell"
        flags = re.DOTALL | re.IGNORECASE
        self.protected = re.compile(PROTECTED_PATTERN, flags)
        self.ancestor = re.compile(ANCESTOR_PATTERN, flags)
        # Once a PowerShell line names a protected path or a directory that holds one,
        # every command in it, piped ones included, must only read or run: the hook
        # has no list of destructive cmdlets.
        self.powershell_near = False
        # Whether the whole request names a protected path or a directory holding one.
        self.line_near = False
        # The directory that earlier cd commands on the line moved to, relative to the
        # repository root, or None when the hook cannot tell.
        self.cwd: str | None = start_directory(start)
        self.alternatives: set[str | None] = set()

    def fold(self, text: str) -> str:
        """Return text as compared: in lower case."""
        return text.lower()

    def resolve(self, word: str) -> str:
        """Return a path operand as seen from the starting directory.

        A relative path is joined to the directory earlier cd commands moved to.
        """
        word = re.sub(r"^[0-9]?[<>]+&?", "", word)
        if self.cwd in (None, ".") or not word or word.startswith("-"):
            return word
        return posixpath.normpath(posixpath.join(self.cwd, word))

    def names_from_cwd(self, words: list[str]) -> tuple[bool, bool]:
        """Return whether words, seen from the starting directory, name protected paths.

        Returns:
            Whether a word names a protected path, and whether one names a directory
            that holds one. After a cd to a directory the hook cannot work out, any
            word may name a protected path when the request names one anywhere.
        """
        if self.cwd is None:
            return self.line_near, self.line_near
        if self.cwd == ".":
            return False, False
        values = map(option_value, words)
        paths = [self.resolve(value) for value in values if not value.startswith("-")]
        strict = any(self.names(path) or self.glob_may_match(path) for path in paths)
        near = any(self.names(path, ancestor=True) for path in paths)
        return strict, near

    def absolute(self, word: str) -> str | None:
        """Return a path operand as an absolute path, or None when it is not known."""
        word = re.sub(r"^[0-9]?[<>]+&?", "", word)
        if word.startswith("~"):
            word = posixpath.expanduser(word)
        if not word or word.startswith("-") or "$" in word:
            return None
        if posixpath.isabs(word):
            return real_path(word)
        if self.cwd is None:
            return None
        return posixpath.normpath(posixpath.join(REPO_ROOT, self.cwd, word))

    def holds_repo(self, word: str) -> bool:
        """Return whether a path operand may be the repository root or a parent of it.

        Such a directory holds every protected path without naming one, as "." does
        at the root, or "../repo" and "/" do anywhere. A glob such as "../*" counts
        when the directory it lists is above the root. When the working directory
        is unknown, "." and ".." count.
        """
        word = option_value(word)
        if word in ("~", "~/") or DIRECTORY_VARIABLE.match(word):
            return True
        glob = GLOB_CHARS.search(word) or BRACE.search(word)
        if glob:
            # The directory the glob lists: the components before the first wildcard.
            word = word[: glob.start()].rpartition("/")[0] or "."
        path = self.absolute(word)
        if path is None:
            plain = posixpath.normpath(word) if word else ""
            return (
                self.cwd is None
                and not word.startswith("-")
                and (plain in (".", "..") or plain.startswith("../"))
            )
        root = self.fold(REPO_ROOT)
        path = self.fold(path).rstrip("/") or "/"
        above = path == "/" or root.startswith(path + "/")
        return above or (path == root and not glob)

    def lists_repo(self, words: list[str]) -> bool:
        """Return whether a command may print paths of the repository's files.

        Such output, piped on, may carry protected paths to a command that does not
        name them, as in "git ls-files | xargs sed -i ...".
        """
        at = command_index(words)
        cmd = unwrap(words[at:]) if at < len(words) else []
        if not cmd:
            return False
        name, args = self.fold(basename(cmd[0])), cmd[1:]
        if name == "uv":
            inner = uv_run_command(args)
            return bool(inner) and self.lists_repo(inner)
        if name == "git":
            i = git_subcommand_index(args)
            if i >= len(args) or args[i] not in GIT_LISTERS:
                return False
            rest = args[i + 1 :]
            paths = rest[rest.index("--") + 1 :] if "--" in rest else []
        elif name in LISTERS or name in PATTERN_LISTERS:
            paths = []
            for arg in args:
                if REDIRECT.match(arg):
                    continue
                if arg.startswith("-") or arg in ("(", "!"):
                    if name == "find":
                        break
                    continue
                paths.append(arg)
            if name in PATTERN_LISTERS and "--files" not in args:
                paths = paths[1:]
        else:
            return False
        return not paths or any(self.holds_repo(path) for path in paths)

    def follow_cd(self, body: str) -> None:
        """Track the working directory through a cd, pushd or popd command."""
        words = without_redirects(words_of(body))
        at = command_index(words)
        cmd = unwrap(words[at:]) if at < len(words) else []
        if not cmd:
            return
        name = self.fold(basename(cmd[0]))
        if name in RETURNS_DIRECTORY:
            self.cwd = None
        if name not in CHANGES_DIRECTORY:
            return
        operands = [word for word in cmd[1:] if not word.startswith("-")]
        target = operands[-1] if operands else "~"
        if UNKNOWN_DIRECTORY.search(target):
            self.cwd = None
        elif posixpath.isabs(target):
            self.cwd = posixpath.normpath(target)
        elif self.cwd is not None:
            self.cwd = posixpath.normpath(posixpath.join(self.cwd, target))

    def matches(self, text: str, *patterns: str) -> bool:
        """Return whether text matches any of the shell patterns."""
        return any(fnmatchcase(self.fold(text), self.fold(p)) for p in patterns)

    def shell_text(self, text: str) -> str:
        """Return the words of a shell line as the shell reads them.

        Quotes and backslash escapes are removed and ANSI-C $'...' strings decoded,
        then the result normalized, so that a quoted or escaped spelling of a
        protected path is recognized. PowerShell escapes with a backtick instead.
        """
        if self.powershell:
            text = text.replace("`", "")
        return normalize(" ".join(words_of(text)))

    def names(self, text: str, ancestor: bool = False) -> bool:
        """Return whether text names a protected path, as written or as read.

        With ``ancestor``, looks for a directory that holds one instead.
        """
        regex = self.ancestor if ancestor else self.protected
        return bool(regex.search(text) or regex.search(self.shell_text(text)))

    def glob_may_match(self, pattern: str) -> bool:
        """Return whether a glob or brace pattern may expand to a protected path.

        Also matches a directory that holds one or a file inside one. Each component
        of the pattern is matched against the components of every protected path,
        starting at the first component or at any later one written without a
        wildcard, so "*/check.sh", ".github/work*" and "/repo/.git*" match but
        "build/*" does not.
        """
        if not (GLOB_CHARS.search(pattern) or BRACE.search(pattern)):
            return False
        while BRACE.search(pattern):
            pattern = BRACE.sub("*", pattern)
        parts = [part for part in pattern.split("/") if part not in ("", ".")]
        for path in PROTECTED_PATHS:
            protected = path.split("/")
            for start in range(len(parts)):
                if start and GLOB_CHARS.search(parts[start]):
                    continue
                if self._parts_match(parts[start:], protected):
                    return True
        return False

    def _parts_match(self, parts: Sequence[str], protected: Sequence[str]) -> bool:
        """Return whether pattern components match a protected path's leading ones."""
        for k in range(min(len(parts), len(protected))):
            if "**" in parts[k]:
                return True
            if not self.matches(protected[k], parts[k]):
                return False
        return True

    def names_glob(self, text: str) -> bool:
        """Return whether any word of a shell line is a glob for a protected path."""
        words = words_of(re.sub(r"[;&|()<>`=]", " ", text))
        return any(self.glob_may_match(word) for word in words)

    def names_any(self, text: str) -> bool:
        """Return whether text names a protected path or a directory holding one."""
        return (
            self.names(text) or self.names(text, ancestor=True) or self.names_glob(text)
        )

    def reads_or_runs(self, cmd: list[str]) -> bool:
        """Return whether a command naming a protected path only reads or runs it."""
        if self.protected.search(cmd[0]) or self.protected.search(self.resolve(cmd[0])):
            return self.safe_script_args(cmd[1:])
        name, args = basename(cmd[0]), cmd[1:]
        if self.fold(name) in READERS:
            return True
        if self.matches(name, "less", "rg", "tree"):
            return not any(
                self.matches(f"{name}:{arg}", *READER_OPTIONS_THAT_WRITE)
                for arg in args
            )
        if self.matches(name, "xxd"):
            return xxd_reads(args)
        if self.matches(name, "git"):
            return self.git_preserves_worktree(args)
        if self.matches(name, *INTERPRETERS):
            return self.runs_protected_script(args)
        if self.matches(name, "uv"):
            inner = uv_run_command(args)
            return bool(inner) and self.reads_or_runs(inner)
        return False

    def destructive(self, cmd: list[str]) -> bool:
        """Return whether a command can delete, move, overwrite or rewrite operands."""
        name, args = basename(cmd[0]), cmd[1:]
        # pytest empties its --basetemp directory before a run.
        if any(self.matches(arg, "--basetemp", "--basetemp=*") for arg in args):
            return True
        if self.fold(name) in DESTRUCTIVE:
            return True
        runner = PACKAGE_RUNNERS.get(self.fold(name))
        if runner and (runner in args or "exec" in args):
            return True
        if self.matches(name, "find"):
            return any(self.fold(arg) in FIND_ACTIONS for arg in args)
        if self.matches(name, "git"):
            if self.git_option_writes(args):
                return True
            sub = git_subcommand(args)
            if sub == "restore":
                return not unstages_only(args[git_subcommand_index(args) + 1 :])
            return sub is None or sub in GIT_WRITES
        if self.matches(name, *CODE_RUNNERS):
            return any(arg in ("-c", "-e", "-") for arg in args)
        if self.matches(name, "uv"):
            inner = uv_run_command(args)
            return bool(inner) and self.destructive(inner)
        return False

    def runs_stdin(self, cmd: list[str]) -> bool:
        """Return whether a shell or interpreter runs code read from standard input."""
        if not self.matches(basename(cmd[0]), *STDIN_RUNNERS):
            return False
        args, i = cmd[1:], 0
        while i < len(args):
            arg = args[i]
            if arg in ("-", "-s", "/dev/stdin"):
                return True
            if REDIRECT_WITH_TARGET.match(arg):
                i += 2
                continue
            if not (arg.startswith("-") or REDIRECT.match(arg)):
                return False
            i += 1
        return True

    def git_option_writes(self, args: list[str]) -> bool:
        """Return whether a git option writes a file or runs another program."""
        return any(self.matches(arg, *GIT_OPTIONS_THAT_WRITE) for arg in args)

    def git_preserves_worktree(self, args: list[str]) -> bool:
        """Allow read commands and restores that update only the index."""
        if self.git_option_writes(args):
            return False
        sub = git_subcommand(args)
        if sub == "restore":
            return unstages_only(args[git_subcommand_index(args) + 1 :])
        return sub in GIT_READS

    def safe_script_args(self, args: list[str]) -> bool:
        """Check positional and --option=value paths passed to a trusted script."""
        for arg in args:
            value = option_value(arg)
            path = self.resolve(value)
            if self.names(value) or self.names(path) or self.glob_may_match(path):
                return False
        return True

    def runs_protected_script(self, args: list[str]) -> bool:
        """Return whether an interpreter's first operand is a protected script."""
        for index, arg in enumerate(args):
            if arg in ("-", "-c", "-e", "-m"):
                return False
            if not arg.startswith("-"):
                return bool(
                    self.protected.search(arg)
                    or self.protected.search(self.resolve(arg))
                ) and self.safe_script_args(args[index + 1 :])
        return False

    def writes_protected(self, words: list[str]) -> bool:
        """Return whether a command's output redirections may write a protected path.

        A target the hook cannot work out before the line runs, or none found where
        the line redirects, counts as protected.
        """
        targets = redirect_targets(words)
        if not targets:
            return True
        for target in targets:
            if UNKNOWN_TARGET.search(target) or self.glob_may_match(target):
                return True
            if self.names(target) or self.names_from_cwd([target])[0]:
                return True
        return False

    def check_command(self, line: str, data_flow: bool = False) -> None:
        """Check each simple command of a shell line.

        Output can carry a path named anywhere on the line to a command that does not
        name it, as in "ls -d .github/* | xargs rm", so a line that names one and
        passes output on is checked as a data flow in all its commands. A
        here-document that names one is a data flow into the command that reads it,
        which may be a shell or interpreter that runs it.
        """
        commands = split_commands(line)
        flowing = [c for c in commands if c.flows]
        if (
            not data_flow
            and flowing
            and (
                self.names_any(line)
                or any(self.lists_repo(words_of(c.text)) for c in flowing)
            )
        ):
            data_flow = True
        directories = {self.cwd}
        parents: list[set[str | None]] = []
        branching = bool(BRANCHING.search(line))
        first = True
        for command in commands:
            while len(parents) < command.depth:
                parents.append(directories)
            flows_in = bool(command.heredoc) and self.names_any(command.heredoc)
            # An initial unconditional cd establishes the starting directory.
            # Later changes may occur in only one arm of a conditional.
            optional = branching and (not first or BRANCHING.search(command.text))
            outcomes = directories.copy() if optional else set()
            for directory in directories:
                self.cwd = directory
                self.alternatives = set()
                self.check_segment(command.text, command.writes, data_flow or flows_in)
                self.follow_cd(command.text)
                outcomes.add(self.cwd)
                outcomes.update(self.alternatives)
            if len(outcomes) > MAX_DIRECTORIES:
                deny(f"BLOCKED: too many possible working directories. {MODIFIES}")
            directories = outcomes
            if command.text.strip():
                first = False
            if command.closes_scope:
                directories = parents.pop()
        self.cwd = directories.pop()
        self.alternatives = directories

    def check_nested(self, cmd: list[str], data_flow: bool = False) -> bool:
        """Check shell arguments, retaining directory changes only for eval."""
        nested = nested_command(cmd)
        if nested is None:
            return False
        cwd = self.cwd
        self.check_command(nested, data_flow)
        if basename(cmd[0]) != "eval":
            self.cwd = cwd
            self.alternatives = set()
        return True

    def check_segment(self, body: str, writes: bool, data_flow: bool) -> None:
        """Check one simple command."""
        words = words_of(body)
        strict_from_cwd, near_from_cwd = self.names_from_cwd(words)
        names = self.names(body) or self.names_glob(body) or strict_from_cwd
        near = (
            self.names(body, ancestor=True)
            or near_from_cwd
            or any(self.holds_repo(word) for word in words)
        )
        strict = names or self.powershell_near
        if not (strict or near or data_flow):
            self.check_unnamed_writes(words)
            return
        if strict and writes and self.writes_protected(words):
            deny(f"BLOCKED: {WRITES}")
        at = command_index(words)
        if at >= len(words):
            return
        cmd = unwrap(words[at:])
        if cmd is None:
            deny(f"BLOCKED: {WRAPPED}")
        if not cmd:
            return
        if built_at_run_time(cmd):
            deny(f"BLOCKED: {BUILT_AT_RUN_TIME}")
        if self.check_nested(cmd, data_flow):
            return
        # Paths named elsewhere on the line can reach this command through a pipe or a
        # command substitution, so it must neither change files nor run code from
        # stdin. tee is let through: it writes only the files it names, checked here.
        if (
            data_flow
            and basename(cmd[0]) != "tee"
            and (self.destructive(cmd) or self.runs_stdin(cmd))
        ):
            deny(f"BLOCKED: {DATA_FLOW}")
        if strict:
            if not self.reads_or_runs(cmd):
                deny(f"BLOCKED: {MODIFIES}")
        elif near and self.destructive(cmd):
            deny(f"BLOCKED: {MODIFIES_ANCESTOR}")

    def check_unnamed_writes(self, words: list[str]) -> None:
        """Deny a command naming no protected path that writes paths a file names.

        A patch or archive names the files it writes, so the line need not.
        """
        at = command_index(words)
        cmd = unwrap(words[at:]) if at < len(words) else []
        if not cmd:
            return
        if self.check_nested(cmd):
            return
        runs = argument_commands(self.fold(basename(cmd[0])), cmd[1:]) or [cmd]
        if any(self.writes_unnamed(run) for run in runs):
            deny(f"BLOCKED: {UNNAMED_WRITES}")

    def writes_unnamed(self, cmd: list[str]) -> bool:
        """Return whether a command may write protected paths a patch or archive names.

        git apply and git am write in the repository unless they only report. Other
        tools write below a destination directory, by default the working directory.
        """
        name, args = self.fold(basename(cmd[0])), cmd[1:]
        if name == "git":
            sub = git_subcommand(args)
            rest = args[git_subcommand_index(args) + 1 :]
            if sub in ("restore", "checkout") and self.destructive(cmd):
                if reads_pathspec_file(rest):
                    deny(f"BLOCKED: {MODIFIES}")
                for word in rest:
                    path = git_pathspec_path(word)
                    if path == "." or self.names_any(path):
                        deny(f"BLOCKED: {MODIFIES}")
            if sub == "apply":
                return "--apply" in rest or not GIT_APPLY_REPORTS.intersection(rest)
            if sub == "am":
                return not any(arg.split("=")[0] in GIT_AM_SAFE for arg in rest)
            return False
        if name == "uv":
            inner = uv_run_command(args)
            return bool(inner) and self.writes_unnamed(inner)
        destinations = extract_destinations(name, args)
        return destinations is not None and any(
            self.unsafe_destination(path) for path in destinations
        )

    def unsafe_destination(self, word: str) -> bool:
        """Return whether a directory may be, hold or lie in a protected path.

        A directory the hook cannot work out counts as unsafe.
        """
        if self.holds_repo(word) or GLOB_CHARS.search(word) or BRACE.search(word):
            return True
        path = self.absolute(word)
        if path is None:
            return True
        root = self.fold(REPO_ROOT) + "/"
        if not self.fold(path + "/").startswith(root):
            return False
        inside = path[len(root) :]
        return self.names(inside) or self.names(inside, ancestor=True)


def extract_destinations(name: str, args: list[str]) -> list[str] | None:
    """Return the directories an extracting or patching command writes below.

    Returns:
        None when the command does not extract or patch, else its destinations. "/"
        stands for anywhere, for members with absolute or parent-directory names.
    """
    words = without_redirects(args)
    destinations: list[str] = []
    if name in TARS:
        first = words[0] if words and not words[0].startswith("-") else ""
        extract, anywhere = "x" in first, "P" in first
        i = 1 if first else 0
        while i < len(words):
            word = words[i]
            if word in ("-C", "--directory"):
                destinations.append(words[i + 1] if i + 1 < len(words) else "")
                i += 1
            elif word.startswith("--directory="):
                destinations.append(word.partition("=")[2])
            elif word in ("--extract", "--get"):
                extract = True
            elif word == "--absolute-names":
                anywhere = True
            elif word.startswith("-C"):
                destinations.append(word[2:])
            elif SHORT_CLUSTER.match(word):
                extract = extract or "x" in word
                anywhere = anywhere or "P" in word
            i += 1
        if not extract:
            return None
        return ["/"] if anywhere else destinations or ["."]
    if name == "unzip":
        i = 0
        while i < len(words):
            word = words[i]
            if word == "-d":
                destinations.append(words[i + 1] if i + 1 < len(words) else "")
                i += 1
            elif word.startswith("-d"):
                destinations.append(word[2:])
            elif word.startswith("-") and not word.startswith("--"):
                if UNZIP_READ_LETTERS.intersection(word[1:]):
                    return None
                if ":" in word:
                    return ["/"]
            i += 1
        return destinations or ["."]
    if name in SEVEN_ZIPS:
        operands = [word for word in words if not word.startswith("-")]
        if operands[:1] not in (["x"], ["e"]):
            return None
        destinations = [word[2:] for word in words if word.startswith("-o")]
        return destinations or ["."]
    if name == "patch":
        if any(word in ("--dry-run", "--check", "-C") for word in words):
            return None
        i = 0
        while i < len(words):
            word = words[i]
            if word in ("-d", "--directory"):
                destinations.append(words[i + 1] if i + 1 < len(words) else "")
                i += 1
            elif word.startswith("--directory="):
                destinations.append(word.partition("=")[2])
            elif word.startswith("-d"):
                destinations.append(word[2:])
            i += 1
        return destinations or ["."]
    if name in ABSOLUTE_EXTRACTORS:
        letter, long = ABSOLUTE_EXTRACTORS[name]
        if any(
            word == long or (SHORT_CLUSTER.match(word) and letter in word)
            for word in words
        ):
            return ["/"]
    return None


def argument_commands(name: str, args: list[str]) -> list[list[str]]:
    """Return the commands that xargs, parallel or find -exec run, else none."""
    if name == "find":
        return [args[k + 1 :] for k, arg in enumerate(args[:-1]) if arg in FIND_RUNNERS]
    if name not in ("xargs", "parallel"):
        return []
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in FEEDER_VALUE_OPTIONS else 1
    return [args[i:]] if i < len(args) else []


def without_redirects(words: list[str]) -> list[str]:
    """Return words without redirections and the targets given after them."""
    kept, i = [], 0
    while i < len(words):
        if REDIRECT_WITH_TARGET.match(words[i]):
            i += 2
        elif REDIRECT.match(words[i]):
            i += 1
        else:
            kept.append(words[i])
            i += 1
    return kept


def normalize(text: str) -> str:
    """Return text with equivalent spellings of a path made the same.

    Joins backslash-newline continuations and collapses "/./", "//" and "dir/../".
    """
    text = text.replace("\\\n", "")
    old = None
    while text != old:
        old = text
        text = text.replace("/./", "/").replace("//", "/")
        match = DOTDOT.match(text)
        if match:
            text = match.group(1) + match.group(3)
    return text


def start_directory(start: str) -> str:
    """Return the directory a request runs from, relative to the repository root.

    Gives "." for the root, and when ``start`` is empty or not an absolute path.
    """
    start = start.replace("\\", "/")
    if not posixpath.isabs(start):
        return "."
    return posixpath.relpath(real_path(start), REPO_ROOT)


def real_path(path: str) -> str:
    """Return an absolute path with symbolic links resolved, as REPO_ROOT is.

    Without this, a path through a link such as macOS's /tmp -> /private/tmp names
    the repository without matching REPO_ROOT.
    """
    return posixpath.normpath(os.path.realpath(path).replace("\\", "/"))


def git_subcommand_index(args: list[str]) -> int:
    """Return the index of git's subcommand after its global options, or len(args)."""
    i = 0
    while i < len(args):
        if args[i] in GIT_VALUE_OPTIONS:
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return i
    return len(args)


def git_subcommand(args: list[str]) -> str | None:
    """Return git's subcommand after its global options.

    Returns:
        The subcommand, an empty string when there is none, or None when a global
        option is missing its value.
    """
    i = 0
    while i < len(args):
        if args[i] in GIT_VALUE_OPTIONS:
            if i + 1 >= len(args):
                return None
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return args[i]
    return ""


def xxd_reads(args: list[str]) -> bool:
    """Return whether xxd has at most an input file, so it writes no output file."""
    operands, i = 0, 0
    while i < len(args):
        if args[i] in XXD_VALUE_OPTIONS:
            if i + 1 >= len(args):
                return False
            i += 2
        else:
            if args[i] == "-" or not args[i].startswith("-"):
                operands += 1
            i += 1
    return operands <= 1


def redirect_targets(words: list[str]) -> list[str]:
    """Return the files a command's output redirections write, attached or separate.

    Leaves out /dev/null and duplicated descriptors such as "2>&1".
    """
    targets, i = [], 0
    while i < len(words):
        match = OUTPUT_REDIRECT.match(words[i])
        if match:
            target = match.group(2)
            if not target:
                target = words[i + 1] if i + 1 < len(words) else ""
                i += 1
            dup = match.group(1).endswith(">&") and re.fullmatch(r"[0-9]*-?", target)
            if not dup and target != "/dev/null":
                targets.append(target)
        i += 1
    return targets


def uv_run_command(args: list[str]) -> list[str]:
    """Return the command that ``uv run`` runs, or an empty list."""
    if args[:1] != ["run"]:
        return []
    i = 1
    while i < len(args):
        if args[i] in UV_RUN_VALUE_OPTIONS:
            i += 2
        elif args[i] == "--":
            return args[i + 1 :]
        elif args[i].startswith("-"):
            i += 1
        else:
            return args[i:]
    return []


def main() -> None:
    """Deny the payload's request when it may change a protected CI file."""
    try:
        payload, args = read_payload()
    except (ValueError, TypeError):
        deny("BLOCKED: CI protection hook received an invalid payload.")
    tool = tool_name(payload)
    checker = Checker(tool, str(payload.get("cwd") or ""))
    if tool not in ("bash", "Bash") and not checker.powershell:
        paths = [args[key] for key in ("path", "file_path", "filePath") if key in args]
        if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0].strip():
            deny("BLOCKED: CI protection hook requires a single valid edit path.")
        path = posixpath.normpath(paths[0].replace("\\", "/"))
        resolved = posixpath.normpath(posixpath.join(checker.cwd or ".", path))
        if checker.protected.search(path) or checker.protected.search(resolved):
            deny(f"BLOCKED: '{path}' is a protected CI file. {MODIFIES}")
        return

    target = args.get("command")
    if not isinstance(target, str):
        deny("BLOCKED: CI protection hook requires a shell command.")
    if checker.powershell:
        target = target.replace("\\", "/")
    target = normalize(target)
    if tool in ("bash", "Bash"):
        checker.line_near = checker.names_any(target)
        checker.check_command(target)
    else:
        checker.powershell_near = checker.names_any(target) or any(
            checker.holds_repo(word)
            for word in words_of(re.sub(r"[;&|()<>]", " ", target))
        )
        checker.check_command(target)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - any failure must deny, never allow
        deny("BLOCKED: CI protection hook could not evaluate this request.")
