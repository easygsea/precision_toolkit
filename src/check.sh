#!/usr/bin/env bash
set -uo pipefail
if [[ $# -gt 1 || (${1:-} != "" && $1 != --quick) ]]; then
  echo "usage: $0 [--quick]" >&2
  exit 2
fi
cd "$(dirname "$0")/.." || exit 1
if ! command -v uv >/dev/null; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi
tmp=$(mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT
FAILED=()
WARNED=()
SKIPPED=()
SKIPPED_TESTS=0

run_step() {
  local name="$1" status=0 log="$tmp/check.log" junit="$tmp/$1.xml"
  local line stats skipped kind="" explicit_skip='^(.*[^.])\.+Skipped$'
  shift
  echo "==> $name"
  if [[ $name == pre-commit ]]; then
    uv run --locked pre-commit run --all-files --color never >"$log" 2>&1 || status=$?
    while IFS= read -r line; do
      if [[ $line =~ $explicit_skip ]]; then
        echo "SKIP ${BASH_REMATCH[1]} (SKIP=${SKIP:-})"
        SKIPPED+=("${BASH_REMATCH[1]}")
      fi
    done <"$log"
  else
    uv run --locked pytest "$@" --junit-xml="$junit" >"$log" 2>&1 || status=$?
    if stats=$(uv run --locked python .github/scripts/check_summary.py stats "$junit"); then
      read -r skipped kind <<<"$stats"
      if ((skipped > 0)); then
        echo "SKIP $name ($skipped tests skipped)"
        SKIPPED_TESTS=$((SKIPPED_TESTS + skipped))
      fi
    else
      status=2
    fi
  fi

  local verbose=${PT_CHECK_VERBOSE:-0} tail_lines=${PT_CHECK_TAIL:-20}
  [[ $verbose == 1 ]] && cat "$log"
  if ((status == 0)); then
    echo "PASS $name"
  elif [[ $status == 1 && $kind == png-only && ${PT_STRICT_PLOTS:-0} != 1 ]]; then
    [[ $verbose != 1 && ${CI:-} == true ]] && grep '^FAILED' "$log"
    echo "WARN $name (only PNG checksum mismatches; expected outside the release container)"
    WARNED+=("$name")
  else
    if [[ $verbose != 1 ]]; then
      echo "--- last $tail_lines lines (PT_CHECK_VERBOSE=1 for all) ---"
      tail -n "$tail_lines" "$log"
    fi
    [[ $name == pre-commit ]] && grep -E 'Failed$' "$log"
    echo "FAIL $name"
    FAILED+=("$name")
  fi
}

opts=(--no-cov -q --tb=short)
run_step pre-commit
if [[ ${1:-} == --quick ]]; then
  run_step "unit tests" tests/unit "${opts[@]}"
else
  run_step "standalone and unit tests" tests/standalone/ tests/unit/ "${opts[@]}"
fi
run_step "CI safeguard tests" tests/ci "${opts[@]}" -n "${PT_CHECK_WORKERS:-4}"
echo
echo "Summary: ${#FAILED[@]} failed, ${#WARNED[@]} warned, $((${#SKIPPED[@]} + SKIPPED_TESTS)) skipped"
[[ ${#WARNED[@]} -gt 0 ]] && printf 'WARN: %s\n' "${WARNED[@]}"
[[ ${#SKIPPED[@]} -gt 0 ]] && printf 'SKIP: %s\n' "${SKIPPED[@]}"
if [[ ${#FAILED[@]} -gt 0 ]]; then
  printf 'FAIL: %s\n' "${FAILED[@]}"
  exit 1
fi
