#!/usr/bin/env bash
# Runs guard.py, and denies when Python 3.9 or later cannot run it, so the hook fails
# closed. -I ignores PYTHON* variables and user site packages; -B writes no bytecode.
set -uo pipefail

if output=$(python3 -I -B "${BASH_SOURCE[0]%/*}/guard.py" "$@"); then
  [[ -z "$output" ]] || printf '%s\n' "$output"
else
  printf '%s\n' '{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: agent hook needs Python 3.9 or later on PATH as python3."}'
fi
