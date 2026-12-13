#!/usr/bin/env bash
# Runs block_dangerous_git.py, the Git safety hook, and denies when Python 3.9 or later
# cannot run it, so the hook fails closed. -I ignores PYTHON* variables and user
# site packages; -B writes no bytecode beside the scripts.
set -uo pipefail

if output=$(python3 -I -B "${BASH_SOURCE[0]%/*}/block_dangerous_git.py" "$@"); then
  [[ -z "$output" ]] || printf '%s\n' "$output"
else
  printf '%s\n' '{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: Git safety hook needs Python 3.9 or later on PATH as python3."}'
fi
