"""Shell parsing and hook plumbing shared by the Copilot hooks.

A guardrail, not a full shell parser: when in doubt it splits more, so the hooks check
more. The hooks run under the system ``python3``, so this module supports Python 3.9.
"""

from __future__ import annotations

import json
import posixpath
import re
import shlex
import sys
from dataclasses import dataclass, field, replace
from typing import Any, NoReturn

RESERVED_WORDS = {
    "!",
    "{",
    "then",
    "do",
    "else",
    "if",
    "elif",
    "while",
    "until",
    "time",
}
# Wrappers that run the word after them when given no options.
PLAIN_WRAPPERS = {"sudo", "env", "command", "exec", "nohup"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
# Shell options that take the next word as their value: long ones, and short ones
# that may end a cluster such as "-euo pipefail".
SHELL_VALUE_OPTIONS = {"--rcfile", "--init-file"}
SHELL_VALUE_LETTERS = "oO"
REDIRECT_WITH_TARGET = re.compile(r"^[0-9]*(?:>|>>|>\||>&|<|<<|<<<)$")
REDIRECT = re.compile(r"^[0-9]*[<>]")
HERE_STRING = re.compile(r"^[0-9]?<<<")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# Characters after which an unquoted "#" starts a comment.
COMMENT_AFTER = " \t\n;&|("
ANSI_C_BODY = re.compile(r"((?:[^'\\]|\\.)*)'", re.DOTALL)
ANSI_C_ESCAPE = re.compile(r"\\([xX][0-9A-Fa-f]{1,2}|[0-7]{1,3}|.)", re.DOTALL)
ANSI_C_ESCAPES = {
    "a": "\a", "b": "\b", "e": "\x1b", "f": "\f", "n": "\n", "r": "\r",
    "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"',
}  # fmt: skip
# Wrappers that run the command after their options, with the options each accepts:
# those that take a value, those that do not, and how many operands come before the
# command. Any other option, such as sudo -s or env -S, makes the command unknown.
WRAPPER_OPTIONS: dict[str, tuple[set[str], set[str], int]] = {
    "sudo": (
        {"-u", "-g", "-C", "-D", "-p", "-r", "-t", "-U", "-T", "-R"},
        {"-A", "-B", "-b", "-E", "-H", "-k", "-N", "-n", "-P", "-S"},
        0,
    ),
    "doas": ({"-u", "-C"}, {"-n"}, 0),
    "env": (
        {"-u", "-C", "--unset", "--chdir"},
        {"-i", "-0", "-", "--ignore-environment"},
        0,
    ),
    "command": (set(), {"-p"}, 0),
    "exec": ({"-a"}, {"-c", "-l"}, 0),
    "nohup": (set(), set(), 0),
    "nice": ({"-n", "--adjustment"}, set(), 0),
    "ionice": ({"-c", "-n"}, {"-t"}, 0),
    "timeout": (
        {"-s", "-k", "--signal", "--kill-after"},
        {"-v", "--verbose", "--foreground", "--preserve-status"},
        1,
    ),
    "stdbuf": ({"-i", "-o", "-e"}, set(), 0),
    "caffeinate": ({"-t", "-w"}, {"-d", "-i", "-m", "-s", "-u"}, 0),
}
# Wrappers that run a command the hooks do not model: they pass it to a shell or
# take it in an option.
OPAQUE_WRAPPERS = {"watch", "flock", "su", "chroot", "runuser", "setsid", "script"}
# Left in a command where a command substitution was taken out, so that a word built
# from one, such as the command word of "$(echo rm) file", is still seen to be one. It
# starts with "$" so that checks for expansions match it, and holds a NUL, which no
# shell line can contain.
SUBSTITUTION = "$\x00"
# A word that is only a substitution or a variable, such as "$x" or "${x}".
WHOLE_EXPANSION = re.compile(r"\$(\x00|[A-Za-z_][A-Za-z0-9_]*|\{[^}]*\}|[0-9@*#?$!-])")
# A PowerShell variable assignment, "$x=...", whose "$" does not name a command.
POWERSHELL_ASSIGNMENT = re.compile(r"^\$[A-Za-z_][\w:]*$|^\$[A-Za-z_][\w:]*=")


@dataclass(frozen=True)
class Command:
    """One simple command of a shell line.

    Attributes:
        text: the command as written.
        writes: whether it redirects output to a file other than /dev/null.
        flows: whether it passes output on through a pipe or command substitution.
        heredoc: the bodies of the here-documents it reads, which it receives as data
            on standard input; a shell it starts runs them as commands.
        depth: number of enclosing subshells and substitutions.
        closes_scope: whether the innermost shell ends after this command.
    """

    text: str
    writes: bool = False
    flows: bool = False
    heredoc: str = ""
    depth: int = 0
    closes_scope: bool = False


def basename(word: str) -> str:
    """Return the last path component of a command word."""
    return word.rsplit("/", 1)[-1]


def _redirect_writes(s: str, i: int) -> tuple[int, bool]:
    """Read the redirection operator starting at ``s[i] == '>'``.

    Returns:
        The index of its last character, and whether it writes to a file.
    """
    while s[i + 1 : i + 2] in (">", "|") and i + 1 < len(s):
        i += 1
    if s[i + 1 : i + 2] == "&":
        i += 1
        return i, s[i + 1 : i + 2] not in tuple("0123456789-") or i + 1 >= len(s)
    rest = s[i + 1 :].lstrip(" ")
    to_null = rest.startswith("/dev/null") and not re.match(
        r"[A-Za-z0-9_.-]", rest[9:10]
    )
    return i, not to_null


@dataclass
class _Frame:
    """The command a substitution or subshell interrupted, resumed when it closes."""

    closer: str
    cur: list[str]
    writes: bool
    flows: bool
    quote: str
    bodies: list[list[str]]
    heredoc: _Heredoc | None


@dataclass
class _Heredoc:
    """A here-document whose body starts after the next unquoted newline."""

    delimiter: str
    strip_tabs: bool
    literal: bool
    body: list[str] = field(default_factory=list)


class _Splitter:
    """The state of split_commands while it reads one line.

    ``quote`` is "", "'", '"', or "<<" while reading an unquoted here-document body,
    where substitutions run but everything else is data.
    """

    def __init__(self, line: str, heredocs: bool = True) -> None:
        self.s = line
        self.heredocs = heredocs
        self.unterminated = False
        self.records: list[tuple[Command, list[list[str]]]] = []
        self.cur: list[str] = []
        self.writes = self.flows = False
        self.bodies: list[list[str]] = []
        self.quote = ""
        self.stack: list[_Frame] = []
        self.pending: list[_Heredoc] = []
        self.heredoc: _Heredoc | None = None
        # Whether the previous character ends a word, so that a "#" starts a comment.
        self.boundary = True

    def finish(self, *, closes_scope: bool = False) -> None:
        """End the current simple command."""
        command = Command(
            "".join(self.cur),
            self.writes,
            self.flows,
            depth=len(self.stack),
            closes_scope=closes_scope,
        )
        self.records.append((command, self.bodies))
        self.cur, self.writes, self.flows, self.bodies = [], False, False, []

    def push(self, closer: str) -> None:
        """Start a substitution, closed by ``closer``, or a subshell, closed by ")".

        A subshell is a command of its own; a substitution passes its output on and
        the command around it resumes when it closes.
        """
        substitution = closer != "("
        if not substitution:
            self.finish()
        frame = _Frame(
            closer,
            self.cur,
            self.writes,
            self.flows or substitution,
            self.quote,
            self.bodies,
            self.heredoc,
        )
        self.stack.append(frame)
        self.cur, self.writes, self.flows = [], False, substitution
        self.quote, self.bodies = "", []

    def pop(self) -> None:
        """End the innermost substitution or subshell; resume the command around it.

        A substitution leaves SUBSTITUTION in the command around it, unless it is in a
        here-document body, which is data.
        """
        self.finish(closes_scope=True)
        frame = self.stack.pop()
        self.cur, self.writes, self.flows = frame.cur, frame.writes, frame.flows
        self.quote, self.bodies, self.heredoc = frame.quote, frame.bodies, frame.heredoc
        if frame.closer != "(" and self.quote != "<<":
            self.cur.append(SUBSTITUTION)

    def read_heredoc_operator(self, i: int) -> int:
        """Read ``<<WORD`` or ``<<-WORD`` at ``s[i]``; return its last index."""
        s, n = self.s, len(self.s)
        j = i + 2
        strip_tabs = s[j : j + 1] == "-"
        j += strip_tabs
        while j < n and s[j] in " \t":
            j += 1
        start, quote = j, ""
        while j < n and (quote or s[j] not in " \t\n;&|()<>"):
            if quote:
                if s[j] == quote:
                    quote = ""
            elif s[j] in "'\"":
                quote = s[j]
            elif s[j] == "\\":
                j += 1
            j += 1
        word = s[start:j]
        delimiter = re.sub(r"\\(.)|[\"']", r"\1", word)
        if delimiter:
            heredoc = _Heredoc(delimiter, strip_tabs, word != delimiter)
            self.pending.append(heredoc)
            self.bodies.append(heredoc.body)
        self.cur.append(s[i:j])
        return j - 1

    def end_of_body(self, i: int) -> int | None:
        """Return the index past the delimiter line at ``s[i]``, if it is one."""
        assert self.heredoc is not None
        end = self.s.find("\n", i)
        end = len(self.s) if end < 0 else end
        text = self.s[i:end]
        if self.heredoc.strip_tabs:
            text = text.lstrip("\t")
        return end + 1 if text == self.heredoc.delimiter else None

    def start_bodies(self, i: int) -> int:
        """Read here-document bodies from ``s[i]``, the start of a line.

        Skips literal bodies, recording their text, and returns at the first body
        whose substitutions run, with ``quote`` set to read it.
        """
        while self.pending:
            self.heredoc = self.pending.pop(0)
            if not self.heredoc.literal:
                past = self.end_of_body(i)
                if past is None:
                    self.quote = "<<"
                    return i
                i = past
                continue
            while i < len(self.s):
                past = self.end_of_body(i)
                if past is not None:
                    i = past
                    break
                end = self.s.find("\n", i)
                end = len(self.s) if end < 0 else end + 1
                self.heredoc.body.append(self.s[i:end])
                i = end
            else:
                self.unterminated = True
        self.heredoc = None
        return i

    def split(self) -> list[Command]:
        """Split the line; see split_commands."""
        s, n, i = self.s, len(self.s), 0
        while i < n:
            ch, nxt = s[i], s[i + 1 : i + 2]
            boundary, self.boundary = self.boundary, False
            if self.quote == "'":
                self.cur.append(ch)
                if ch == "'":
                    self.quote = ""
            elif self.quote == "$'":
                # An ANSI-C string, where a backslash escapes the next character.
                self.cur.append(s[i : i + 2] if ch == "\\" else ch)
                i += ch == "\\"
                if ch == "'":
                    self.quote = ""
            elif not self.quote and ch == "#" and boundary:
                # A comment runs to the end of the line, quotes in it included.
                end = s.find("\n", i)
                i = (n if end < 0 else end) - 1
            elif not self.quote and ch + nxt == "$'":
                self.quote = "$'"
                self.cur.append(ch + nxt)
                i += 1
            elif ch == "\\":
                if self.quote == "<<":
                    assert self.heredoc is not None
                    self.heredoc.body.append(ch + nxt)
                else:
                    self.cur.append(ch + nxt)
                i += 1
            elif ch == "`":
                if self.stack and self.stack[-1].closer == "`" and not self.quote:
                    self.pop()
                else:
                    self.push("`")
            elif ch + nxt == "$(" or (not self.quote and ch in "<>" and nxt == "("):
                self.push(")")
                i += 1
            elif self.quote == '"':
                self.cur.append(ch)
                if ch == '"':
                    self.quote = ""
            elif self.quote == "<<":
                assert self.heredoc is not None
                self.heredoc.body.append(ch)
                if ch == "\n":
                    past = self.end_of_body(i + 1)
                    if past is not None:
                        self.quote = ""
                        i = self.start_bodies(past) - 1
            elif ch in "'\"":
                self.quote = ch
                self.cur.append(ch)
            elif ch == "(":
                self.push("(")
            elif ch == ")":
                if self.stack and self.stack[-1].closer in ")(":
                    self.pop()
                else:
                    self.finish()
            elif ch == "|":
                if nxt == "|":
                    i += 1
                else:
                    # "|&" pipes standard error too: one pipe, not a pipe and an "&".
                    i += nxt == "&"
                    self.flows = True
                self.finish()
            elif ch == "\n":
                self.finish()
                i = self.start_bodies(i + 1) - 1
            elif ch in ";&":
                self.finish()
            elif ch + nxt == "<<":
                # "<<<" is a here-string, not a here-document.
                operator = "<<<" if s[i + 2 : i + 3] == "<" else "<<"
                if operator == "<<" and self.heredocs:
                    i = self.read_heredoc_operator(i)
                else:
                    # Keep a here-string operator apart from the command word before
                    # it, so that "bash<<<'git push'" runs bash; "0<<<" keeps its fd.
                    if operator == "<<<" and self.cur and not self.cur[-1].isdigit():
                        self.cur.append(" ")
                    self.cur.append(operator)
                    i += len(operator) - 1
            elif ch in "<>":
                # shlex needs a boundary before an attached redirect. Keep a
                # standalone file descriptor with its operator (e.g. 2>log).
                if self.cur and not boundary and not self.cur[-1].isdigit():
                    self.cur.append(" ")
                start = i
                if ch == ">":
                    i, writes_file = _redirect_writes(s, i)
                    self.writes = self.writes or writes_file
                self.cur.append(s[start : i + 1])
            else:
                self.cur.append(ch)
            if not self.quote and ch in COMMENT_AFTER:
                self.boundary = True
            i += 1
        self.unterminated = self.unterminated or self.quote == "<<"
        while self.stack:
            self.pop()
        self.finish()
        return [
            replace(command, heredoc="".join("".join(b) for b in bodies))
            if bodies
            else command
            for command, bodies in self.records
        ]


def split_commands(line: str) -> list[Command]:
    """Split a shell line into its simple commands.

    Splits on ; & | ( ) and newlines outside quotes. A command substitution, $(...),
    `...` or <(...), is a command of its own with its own quoting, inside double quotes
    and unquoted here-documents too, and the command around it continues after it.
    Single-quoted text and ANSI-C $'...' strings are never split, and an unquoted "#"
    at the start of a word starts a comment, which is dropped. A here-document body is
    not a command: it is returned as the ``heredoc`` of the command that reads it.
    """
    splitter = _Splitter(line)
    commands = splitter.split()
    if splitter.unterminated:
        # Bash reads past an unrecognized "<<", as in "let x=1<<2", to the end of the
        # line: check every line as commands rather than hide them in a body.
        return _Splitter(line, heredocs=False).split()
    return commands


def decode_ansi_c(text: str) -> str:
    """Decode the backslash escapes of an ANSI-C $'...' string, as printf %b does."""

    def replace(match: re.Match[str]) -> str:
        escape = match.group(1)
        if escape[0] in "xX":
            return chr(int(escape[1:], 16))
        if escape[0] in "01234567":
            return chr(int(escape, 8))
        return ANSI_C_ESCAPES.get(escape, "\\" + escape)

    return ANSI_C_ESCAPE.sub(replace, text)


def expand_quoting(text: str) -> str:
    """Rewrite Bash's ANSI-C $'...' and locale $"..." strings as plain quotes.

    Only unquoted ones are rewritten: inside quotes a "$" is literal. The decoded text
    is re-quoted, so the words it belongs to stay as Bash reads them.
    """
    out, i, n, quote = [], 0, len(text), ""
    while i < n:
        ch = text[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            out.append(text[i : i + 2])
            i += 2
            continue
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif text.startswith("$'", i):
            match = ANSI_C_BODY.match(text, i + 2)
            if match:
                out.append(shlex.quote(decode_ansi_c(match.group(1))))
                i = match.end()
                continue
        elif text.startswith('$"', i):
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def words_of(text: str) -> list[str]:
    """Return the words of a shell command, with quotes removed.

    ANSI-C $'...' strings are decoded. A quoted empty word, as in ``-m ''``, is kept,
    since the command receives it and it may be an option's value. When the quotes
    do not balance, splits on blanks and drops the quotes instead.
    """
    text = expand_quoting(text)
    try:
        return shlex.split(text)
    except ValueError:
        return re.sub("[\"']", "", text).split()


def git_pathspec_path(token: str) -> str:
    """Strip Git pathspec magic and normalize whole-tree selections to a dot.

    An exclusion without a positive pathspec starts from the whole tree. Treat
    exclusions conservatively because a checkout operand may be a revision.
    """
    if token.startswith(":("):
        magic, separator, path = token[2:].partition(")")
        if not separator or {"exclude", "!", "^"}.intersection(magic.split(",")):
            return "."
    elif token.startswith(":"):
        path = token[1:].lstrip("/")
        if path.startswith(("!", "^")):
            return "."
        path = path.removeprefix(":")
    else:
        path = token
    path = posixpath.normpath(path)
    return "." if re.fullmatch(r"\*+(?:/\*+)*", path) else path


def reads_pathspec_file(args: list[str]) -> bool:
    """Recognize --pathspec-from-file and its abbreviations before the path list."""
    for token in args:
        if token == "--":
            break
        name = token.partition("=")[0]
        if name.startswith("--pat") and "--pathspec-from-file".startswith(name):
            return True
    return False


def unstages_only(args: list[str]) -> bool:
    """Check git restore destinations, given only arguments after the subcommand."""
    staged = worktree = False
    tokens = iter(args)
    for token in tokens:
        if token == "--":
            break
        if token.startswith("--"):
            name, equals, _ = token.partition("=")
            if "--staged".startswith(name):
                staged = True
            elif "--no-staged".startswith(name):
                staged = False
            elif "--worktree".startswith(name):
                worktree = True
            elif "--no-worktree".startswith(name):
                worktree = False
            elif not equals and any(
                option.startswith(name)
                for option in ("--source", "--conflict", "--pathspec-from-file")
            ):
                next(tokens, None)
        elif token.startswith("-"):
            for i, flag in enumerate(token[1:], 1):
                if flag == "s":
                    # The source revision consumes the rest of the cluster or next word.
                    if i == len(token) - 1:
                        next(tokens, None)
                    break
                if flag == "S":
                    staged = True
                elif flag == "W":
                    worktree = True
    return staged and not worktree


def command_index(words: list[str]) -> int:
    """Return the index of the command word, or ``len(words)`` when there is none.

    Skips reserved words, with the options of ``time`` and the name ``coproc`` gives a
    compound command, assignments, redirections, and a wrapper such as sudo given no
    options, which runs the word after it.
    """
    i, n = 0, len(words)
    while i < n:
        word = words[i]
        if word == "time":
            i += 1
            while i < n and words[i] in ("-p", "--"):
                i += 1
        elif word == "coproc":
            # "coproc NAME { ...; }" names the coprocess; "coproc cmd" runs cmd.
            i += 2 if i + 2 < n and words[i + 2] in ("{", "(") else 1
        elif word in RESERVED_WORDS:
            i += 1
        elif word in PLAIN_WRAPPERS:
            if i + 1 < n and words[i + 1].startswith("-"):
                break
            i += 1
        elif REDIRECT_WITH_TARGET.match(word):
            i += 2
        elif REDIRECT.match(word) or ASSIGNMENT.match(word):
            i += 1
        else:
            break
    return min(i, n)


def built_at_run_time(words: list[str], whole: bool = False) -> bool:
    """Return whether the command word ``words[0]`` is built when the line runs.

    The command a word such as "$(echo rm)", "$cmd" or "g$(echo it)" names cannot be
    known before the line runs. A directory built so, as in "$VIRTUAL_ENV/bin/python",
    is fine: only the last path component names the command. A PowerShell assignment,
    "$x = ...", runs no command named by its "$".

    Args:
        words: the command word and its arguments.
        whole: only count a word that is nothing but a substitution or a variable, and
            is followed by arguments, as when any later word may be the command word.
    """
    if not words:
        return False
    word = words[0]
    if whole:
        return bool(WHOLE_EXPANSION.fullmatch(word)) and len(words) > 1
    if "$" not in basename(word):
        return False
    assigns = POWERSHELL_ASSIGNMENT.match(word) and (
        "=" in word or words[1:2] in (["="], ["+="], ["-="])
    )
    return not assigns


def unwrap(words: list[str]) -> list[str] | None:
    """Return the command that a chain of wrappers such as ``sudo -u root`` runs.

    Args:
        words: the command word and its arguments.

    Returns:
        The innermost command, which is empty when a wrapper runs none, or None when
        a wrapper's options are not ones it knows, so the command it runs is unknown.
    """
    while words:
        name = basename(words[0])
        if name in OPAQUE_WRAPPERS:
            return None
        if name not in WRAPPER_OPTIONS:
            return words
        value_options, flags, operands = WRAPPER_OPTIONS[name]
        i = 1
        while i < len(words) and words[i].startswith("-"):
            if words[i] == "--":
                i += 1
                break
            if words[i] in value_options:
                i += 2
            elif words[i] in flags:
                i += 1
            else:
                return None
        i += operands
        if i > len(words):
            return []
        rest = words[i:]
        words = rest[command_index(rest) :]
    return words


def nested_command(words: list[str]) -> str | None:
    """Return the command line that eval or a shell's -c option runs.

    Args:
        words: the command word and its arguments.

    Returns:
        The nested command line, or None for any other command.
    """
    name, args = basename(words[0]), words[1:]
    if name == "eval":
        return " ".join(args)
    if name not in SHELLS:
        return None
    c_flag = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("--", "-"):
            i += 1
            break
        if arg in SHELL_VALUE_OPTIONS:
            i += 2
        elif arg.startswith("--"):
            i += 1
        elif len(arg) > 1 and arg[0] in "-+":
            # A cluster such as "-euo pipefail" or "+O extglob": each value-taking
            # letter consumes the next word, which is never the command line.
            c_flag = c_flag or "c" in arg
            i += 1 + sum(arg.count(letter) for letter in SHELL_VALUE_LETTERS)
        else:
            break
    return " ".join(args[i:]) if c_flag and i < len(args) else None


def here_strings(words: list[str]) -> list[str]:
    """Return the text of the here-strings, ``<<< text``, among a command's words."""
    texts = []
    for i, word in enumerate(words):
        match = HERE_STRING.match(word)
        if match:
            rest = word[match.end() :]
            texts.append(rest or (words[i + 1] if i + 1 < len(words) else ""))
    return texts


def deny(reason: str) -> NoReturn:
    """Print a Copilot denial and stop the hook."""
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    print(json.dumps(decision, ensure_ascii=False, separators=(",", ":")))
    sys.exit(0)


def read_payload() -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the hook payload from standard input.

    Returns:
        The payload, and the tool arguments from ``tool_input`` (``PreToolUse``) or
        the JSON string ``toolArgs`` (Copilot CLI).

    Raises:
        ValueError: the payload or its tool arguments are not JSON.
        TypeError: the payload or its tool arguments are not JSON objects.
    """
    payload = json.loads(sys.stdin.read())
    if not isinstance(payload, dict):
        raise TypeError("payload is not an object")
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        if not isinstance(payload.get("toolArgs"), str):
            raise TypeError("missing tool arguments")
        args = json.loads(payload["toolArgs"])
    if not isinstance(args, dict):
        raise TypeError("tool arguments are not an object")
    return payload, args


def tool_name(payload: dict[str, Any]) -> str:
    """Return the name of the tool the payload is for."""
    return str(payload.get("toolName") or payload.get("tool_name") or "")
