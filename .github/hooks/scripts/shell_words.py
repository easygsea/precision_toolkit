"""Shell parsing and hook plumbing shared by the Copilot hooks.

A guardrail, not a full shell parser: when in doubt it splits more, so the hooks check
more. The hooks run under the system ``python3``, so this module supports Python 3.9.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from dataclasses import dataclass, field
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
REDIRECT_WITH_TARGET = re.compile(r"^(?:>|>>|<|<<|<<<|[0-9]>|[0-9]>>|[0-9]<)$")
REDIRECT = re.compile(r"^[0-9]?[<>]")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


@dataclass(frozen=True)
class Command:
    """One simple command of a shell line.

    Attributes:
        text: the command as written.
        writes: whether it redirects output to a file other than /dev/null.
        flows: whether it passes output on through a pipe or command substitution.
        heredoc: the bodies of the here-documents it reads, which it receives as data
            on standard input; a shell it starts runs them as commands.
    """

    text: str
    writes: bool = False
    flows: bool = False
    heredoc: str = ""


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
        self.records: list[tuple[str, bool, bool, list[list[str]]]] = []
        self.cur: list[str] = []
        self.writes = self.flows = False
        self.bodies: list[list[str]] = []
        self.quote = ""
        self.stack: list[_Frame] = []
        self.pending: list[_Heredoc] = []
        self.heredoc: _Heredoc | None = None

    def finish(self) -> None:
        """End the current simple command."""
        self.records.append(("".join(self.cur), self.writes, self.flows, self.bodies))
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
        """End the innermost substitution or subshell; resume the command around it."""
        self.finish()
        frame = self.stack.pop()
        self.cur, self.writes, self.flows = frame.cur, frame.writes, frame.flows
        self.quote, self.bodies, self.heredoc = frame.quote, frame.bodies, frame.heredoc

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
            if self.quote == "'":
                self.cur.append(ch)
                if ch == "'":
                    self.quote = ""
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
                    self.cur.append(operator)
                    i += len(operator) - 1
            elif ch == ">":
                start = i
                i, writes_file = _redirect_writes(s, i)
                self.cur.append(s[start : i + 1])
                self.writes = self.writes or writes_file
            else:
                self.cur.append(ch)
            i += 1
        self.unterminated = self.unterminated or self.quote == "<<"
        while self.stack:
            self.pop()
        self.finish()
        return [
            Command(text, writes, flows, "".join("".join(b) for b in bodies))
            for text, writes, flows, bodies in self.records
        ]


def split_commands(line: str) -> list[Command]:
    """Split a shell line into its simple commands.

    Splits on ; & | ( ) and newlines outside quotes. A command substitution, $(...),
    `...` or <(...), is a command of its own with its own quoting, inside double quotes
    and unquoted here-documents too, and the command around it continues after it.
    Single-quoted text is never split. A here-document body is not a command: it is
    returned as the ``heredoc`` of the command that reads it.
    """
    splitter = _Splitter(line)
    commands = splitter.split()
    if splitter.unterminated:
        # Bash reads past an unrecognized "<<", as in "let x=1<<2", to the end of the
        # line: check every line as commands rather than hide them in a body.
        return _Splitter(line, heredocs=False).split()
    return commands


def words_of(text: str) -> list[str]:
    """Return the non-empty words of a shell command, with quotes removed.

    When the quotes do not balance, splits on blanks and drops the quotes instead.
    """
    try:
        words = shlex.split(text)
    except ValueError:
        words = re.sub("[\"']", "", text).split()
    return [word for word in words if word]


def command_index(words: list[str]) -> int:
    """Return the index of the command word, or ``len(words)`` when there is none.

    Skips reserved words, assignments, redirections, and a wrapper such as sudo given
    no options, which runs the word after it.
    """
    i, n = 0, len(words)
    while i < n:
        word = words[i]
        if word in RESERVED_WORDS:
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
    for i, arg in enumerate(args):
        if not arg.startswith("-"):
            return " ".join(args[i:]) if c_flag else None
        if not arg.startswith("--") and "c" in arg:
            c_flag = True
    return None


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
