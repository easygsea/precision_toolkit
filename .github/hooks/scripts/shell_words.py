"""Shell parsing and hook plumbing shared by the Copilot hooks.

A guardrail, not a full shell parser: when in doubt it splits more, so the hooks check
more. The hooks run under the system ``python3``, so this module supports Python 3.9.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from dataclasses import dataclass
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
SEPARATORS = set(";&()\n")


@dataclass(frozen=True)
class Command:
    """One simple command of a shell line.

    Attributes:
        text: the command as written.
        writes: whether it redirects output to a file other than /dev/null.
        flows: whether it passes output on through a pipe or command substitution.
    """

    text: str
    writes: bool = False
    flows: bool = False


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


def split_commands(line: str) -> list[Command]:
    """Split a shell line into its simple commands.

    Splits on ; & | ( ) ` and newlines outside quotes, and on $( ` and ) inside
    double quotes, where command substitution still runs. Single-quoted text is never
    split.
    """
    commands: list[Command] = []
    cur: list[str] = []
    quote = ""
    writes = flows = False
    i, n = 0, len(line)
    while i < n:
        ch, nxt = line[i], line[i + 1 : i + 2]
        split = False
        if quote == "'":
            cur.append(ch)
            if ch == "'":
                quote = ""
        elif ch == "\\":
            cur.append(ch + nxt)
            i += 1
        elif quote == '"' and ch == '"':
            cur.append(ch)
            quote = ""
        elif quote == '"' and ch not in "`)" and ch + nxt != "$(":
            cur.append(ch)
        elif ch in "'\"":
            quote = ch
            cur.append(ch)
        elif ch == "`":
            flows = split = True
        elif ch in "$<" and nxt == "(":
            flows = split = True
            i += 1
        elif ch == "|":
            if nxt == "|":
                i += 1
            else:
                flows = True
            split = True
        elif ch in SEPARATORS:
            split = True
        elif ch == ">":
            start = i
            i, writes_file = _redirect_writes(line, i)
            cur.append(line[start : i + 1])
            writes = writes or writes_file
        else:
            cur.append(ch)
        if split:
            commands.append(Command("".join(cur), writes, flows))
            cur, writes, flows = [], False, False
        i += 1
    commands.append(Command("".join(cur), writes, flows))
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
