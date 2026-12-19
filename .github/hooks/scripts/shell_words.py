"""Shell parsing and hook plumbing shared by the agent hooks.

The hooks are guardrails against an agent's mistakes, not a sandbox: this module splits
a shell line into simple commands well enough to see what each one runs. Deliberate
evasion, such as a command name built at run time or text piped into a shell, is out of
scope; CODEOWNERS and branch protection enforce the boundary. The hooks run under the
system ``python3``, so this module supports Python 3.9.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from dataclasses import dataclass, field
from typing import Any, NoReturn

OPERATORS = ";&|()<>\n"
SUBSTITUTION = "$SUB"
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z0-9_.-]+)\2")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PATCH_TOOLS = {"apply_patch"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "pwsh", "powershell"}
WRAPPERS = {
    "sudo": {"-u", "-g", "-C", "-D", "-p", "-r", "-t", "-U", "-T", "-R"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "--unset", "--chdir"},
    "command": set(),
    "exec": {"-a"},
    "nohup": set(),
    "time": set(),
    "nice": {"-n"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "stdbuf": {"-i", "-o", "-e"},
    "setsid": set(),
    "caffeinate": {"-t", "-w"},
    "xargs": {"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s"},
    "parallel": {"-j", "-S", "--jobs"},
    "uvx": {"--from", "--with", "-p", "--python"},
    "watch": {"-n", "-d"},
}
RESERVED = ("!", "{", "if", "then", "do", "else", "elif", "while", "until", "coproc")
WRAPPERS.update({word: set() for word in RESERVED})
WRAPPERS["uv"] = set()
WRAPPERS["run"] = {
    "--with",
    "--group",
    "--only-group",
    "--extra",
    "--package",
    "-p",
    "--python",
    "--directory",
    "--project",
    "--env-file",
}


@dataclass
class Command:
    """One simple command: its words, and the files its output redirections write."""

    words: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    piped: bool = False
    redirected_input: bool = False


def basename(word: str) -> str:
    """Return the last path component of a command word."""
    return word.rsplit("/", 1)[-1]


def _closing(line: str, i: int) -> int:
    """Return the index of the ")" that closes the "(" before ``line[i]``."""
    depth = 1
    while i < len(line) and depth:
        depth += {"(": 1, ")": -1}.get(line[i], 0)
        i += 1
    return i - 1 if depth == 0 else i


def _scan(line: str, heredocs: bool = True) -> tuple[str, list[str]]:
    """Drop comments and here-document bodies, and take out command substitutions.

    Returns:
        The line, and the text of its substitutions. When a here-document has no end,
        as with the "<<" in "let x=1<<2", the line is scanned again without them.
    """
    out: list[str] = []
    subs: list[str] = []
    pending: list[re.Match[str]] = []
    i, n, quote = 0, len(line), ""
    while i < n:
        ch = line[i]
        if ch == "\\" and quote != "'":
            out.append(line[i : i + 2])
            i += 2
            continue
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "`" or line.startswith("$(", i) or line.startswith(("<(", ">("), i):
            if ch == "`":
                end = line.find("`", i + 1)
                end = n if end < 0 else end
                subs.append(line[i + 1 : end])
            else:
                end = _closing(line, i + 2)
                subs.append(line[i + 2 : end])
            out.append(SUBSTITUTION)
            i = end + 1
            continue
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (not out or out[-1][-1] in " \t\n;&|()"):
            end = line.find("\n", i)
            i = n if end < 0 else end
            continue
        elif heredocs and (match := HEREDOC.match(line, i)):
            pending.append(match)
            i = match.end()
            continue
        elif ch == "\n" and pending:
            out.append(ch)
            i += 1
            for match in pending:
                while True:
                    if i >= n:
                        return _scan(line, heredocs=False)
                    end = line.find("\n", i)
                    end = n if end < 0 else end
                    text = line[i:end]
                    i = end + 1
                    if (text.lstrip("\t") if match[1] else text) == match[3]:
                        break
            pending = []
            continue
        out.append(ch)
        i += 1
    return ("".join(out), subs) if not pending else _scan(line, heredocs=False)


def _tokens(text: str) -> list[str]:
    """Split text into words and operator runs, removing quotes."""
    for attempt in (text, re.sub("[\"']", "", text)):
        lexer = shlex.shlex(attempt, posix=True, punctuation_chars=OPERATORS)
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        lexer.commenters = ""
        try:
            return list(lexer)
        except ValueError:
            continue
    return text.split()


def split_commands(line: str) -> list[Command]:
    """Split a shell line into its simple commands, substitutions included.

    Splits on unquoted ; & | ( ) and newlines, after joining backslash-newline
    continuations. A here-document body is data and is dropped, as are comments.
    """
    line = line.replace("\\\n", "")
    text, subs = _scan(line)
    commands = [command for sub in subs for command in split_commands(sub)]
    current = Command()
    tokens = _tokens(text)
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if not token or set(token) - set(OPERATORS):
            current.words.append(token)
        elif "<" in token or ">" in token:
            current.redirected_input |= "<" in token
            target = tokens[i + 1] if i + 1 < len(tokens) else ""
            if current.words and current.words[-1].isdigit():
                current.words.pop()
            duplicate = token.endswith("&") and re.fullmatch(r"[0-9]*-?", target)
            if ">" in token and not duplicate and target != "/dev/null":
                current.writes.append(target)
            i += 1
        elif current.words or current.writes:
            commands.append(current)
            current = Command(piped=token.strip() in ("|", "|&"))
        i += 1
    if current.words or current.writes:
        commands.append(current)
    return commands


def unwrap(words: list[str]) -> list[str]:
    """Return the command that assignments and wrappers such as ``sudo -u x`` run."""
    i = 0
    while i < len(words):
        name = basename(words[i])
        if ASSIGNMENT.match(words[i]):
            i += 1
        elif name in WRAPPERS:
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in WRAPPERS[name] else 1
            i += name == "timeout"
        elif name == "find":
            runs = [k for k, w in enumerate(words) if w in ("-exec", "-execdir", "-ok")]
            return words[runs[0] + 1 :] if runs else words[i:]
        else:
            break
    return words[i:]


def nested_command(words: list[str]) -> str | None:
    """Return the command line that eval or a shell's -c option runs, else None."""
    name = basename(words[0]) if words else ""
    if name == "eval":
        return " ".join(words[1:])
    if name not in SHELLS:
        return None
    i, runs = 1, False
    while i < len(words) and words[i][:1] in "-+" and words[i] not in ("-", "--"):
        option = words[i]
        runs = runs or (not option.startswith("--") and "c" in option)
        takes_value = option in ("--rcfile", "--init-file") or (
            not option.startswith("--") and option[-1] in "oO"
        )
        i += 2 if takes_value else 1
    i += words[i : i + 1] in (["-"], ["--"])
    return words[i] if runs and i < len(words) else None


def deny(reason: str) -> NoReturn:
    """Print a hook denial and stop."""
    decision = {"permissionDecision": "deny", "permissionDecisionReason": reason}
    print(json.dumps(decision, ensure_ascii=False, separators=(",", ":")))
    sys.exit(0)


def read_payload() -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the hook payload and its tool arguments from standard input.

    The arguments come from ``tool_input`` (``PreToolUse``) or ``toolArgs`` (Copilot),
    a JSON object or a string holding one. ``apply_patch`` may instead send the patch
    text itself, returned as ``{"input": text}``. A malformed payload raises
    ValueError, TypeError, KeyError or AttributeError.
    """
    payload = json.loads(sys.stdin.read())
    args = payload.get("tool_input")
    if not isinstance(args, dict):
        args = (payload.get("toolArgs") or {}) if args is None else args
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                if tool_name(payload) not in PATCH_TOOLS:
                    raise
                args = {"input": args}
    if not isinstance(args, dict):
        raise TypeError("tool arguments are not an object")
    return payload, args


def tool_name(payload: dict[str, Any]) -> str:
    """Return the name of the tool the payload is for."""
    return str(payload.get("toolName") or payload.get("tool_name") or "")
