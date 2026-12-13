"""Agent hook that blocks destructive Git commands and changes to protected CI files.

Reads a ``preToolUse`` (Copilot CLI) or ``PreToolUse`` payload on standard input and
prints a JSON denial, with exit status 0, or nothing to allow the request. Run through
``agent-guard.sh``, which denies when Python cannot run this script.
"""

from __future__ import annotations

import sys
from pathlib import Path

# python3 -I leaves the script's directory off the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import block_dangerous_git
import protect_ci
from shell_words import deny, read_payload, tool_name

SHELL_TOOLS = {"bash", "Bash", "powershell"}


def main() -> None:
    """Deny the payload's request when it is destructive or may change CI files."""
    if len(sys.argv) > 1:
        deny(f"BLOCKED: agent hook received unexpected arguments: {sys.argv[1:]}.")
    try:
        payload, args = read_payload()
    except (ValueError, TypeError, KeyError, AttributeError):
        deny("BLOCKED: agent hook received an invalid payload.")
    tool = tool_name(payload)
    cwd = protect_ci.start_directory(str(payload.get("cwd") or ""))
    if tool not in SHELL_TOOLS:
        paths = [args[key] for key in ("path", "file_path", "filePath") if key in args]
        if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0].strip():
            deny("BLOCKED: agent hook requires a single valid edit path.")
        protect_ci.check_edit(paths[0], cwd)
        return
    command = args.get("command")
    if not isinstance(command, str):
        deny("BLOCKED: agent hook requires a shell command.")
    # PowerShell separates paths with backslashes and escapes with backticks.
    if tool == "powershell":
        command = command.replace("\\", "/").replace("`", "")
    try:
        block_dangerous_git.check_line(command)
    except block_dangerous_git.Blocked as blocked:
        reason = f"'{command}' {blocked}. The user has prevented you from doing this."
        deny(f"BLOCKED: {reason}")
    protect_ci.Checker(cwd).check_line(command)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - any failure must deny, never allow
        deny("BLOCKED: agent hook could not evaluate this request.")
