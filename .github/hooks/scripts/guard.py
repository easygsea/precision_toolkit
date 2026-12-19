"""Agent hook that blocks destructive Git commands and changes to protected CI files.

Reads a ``preToolUse`` (Copilot CLI) or ``PreToolUse`` payload on standard input and
prints a JSON denial, with exit status 0, or nothing to allow the request. Run through
``agent-guard.sh``, which denies when Python cannot run this script.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import block_dangerous_git
import protect_ci
from shell_words import PATCH_TOOLS, deny, read_payload, split_commands, tool_name

SHELL_TOOLS = {"bash", "Bash", "powershell"}
EDIT_TOOLS = {"edit", "create", "Edit", "Write", "MultiEdit", ""}
READ_TOOLS = {"view", "Read", "Grep", "Glob", "LS"}
PATCH_PATH = re.compile(r"^\*\*\* (?:\w+ File|Move to): *(.*?)\s*$", re.MULTILINE)


def main() -> None:
    """Deny the payload's request when it is destructive or may change CI files."""
    if len(sys.argv) > 1:
        deny(f"BLOCKED: agent hook received unexpected arguments: {sys.argv[1:]}.")
    try:
        payload, args = read_payload()
    except (ValueError, TypeError, KeyError, AttributeError):
        deny("BLOCKED: agent hook received an invalid payload.")
    tool = tool_name(payload)
    if tool in READ_TOOLS or (
        tool == "str_replace_editor" and args.get("command") == "view"
    ):
        return
    cwd = protect_ci.start_directory(str(payload.get("cwd") or ""))
    if tool in PATCH_TOOLS:
        text = "\n".join(v for v in args.values() if isinstance(v, str))
        paths = PATCH_PATH.findall(text)
        if not paths or not all(path.strip() for path in paths):
            deny("BLOCKED: agent hook requires a patch that names the files it edits.")
        for path in paths:
            protect_ci.check_edit(path, cwd)
        return
    if tool not in SHELL_TOOLS:
        paths = [args[key] for key in ("path", "file_path", "filePath") if key in args]
        if not paths and tool not in EDIT_TOOLS:
            return
        if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0].strip():
            deny("BLOCKED: agent hook requires a single valid edit path.")
        protect_ci.check_edit(paths[0], cwd)
        return
    command = args.get("command")
    if not isinstance(command, str):
        deny("BLOCKED: agent hook requires a shell command.")
    if tool == "powershell":
        command = command.replace("\\", "/").replace("`", "")
    commands = split_commands(command)
    try:
        for cmd in commands:
            block_dangerous_git.check_words(cmd.words)
    except block_dangerous_git.Blocked as blocked:
        reason = f"'{command}' {blocked}. The user has prevented you from doing this."
        deny(f"BLOCKED: {reason}")
    protect_ci.check_commands(commands, cwd)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        deny("BLOCKED: agent hook could not evaluate this request.")
