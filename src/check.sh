#!/usr/bin/env bash
set -uo pipefail
MODE="default"
case "${1:-}" in
"") ;;
--quick) MODE="quick" ;;
*)
  echo "usage: $0 [--quick]" >&2
  exit 2
  ;;
esac
cd "$(dirname "$0")/.." || exit 1
FAILED=()
WARNED=()
SKIPPED=()
SKIPPED_TESTS=0
have() { command -v "$1" >/dev/null 2>&1; }
TAIL_LINES="${PT_CHECK_TAIL:-20}"
show_log() {
  if [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]]; then
    cat "$1"
  else
    echo "--- last ${TAIL_LINES} lines (PT_CHECK_VERBOSE=1 for all) ---"
    tail -n "${TAIL_LINES}" "$1"
  fi
}
run_pre_commit() {
  local name="pre-commit" log line status=0
  log="$(mktemp)"
  echo "==> ${name}"
  uv run --locked pre-commit run --all-files --color never >"${log}" 2>&1 || status=$?
  local explicit_skip='^(.*[^.])\.+Skipped$'
  while IFS= read -r line; do
    if [[ "$line" =~ ${explicit_skip} ]]; then
      skip_step "${BASH_REMATCH[1]}" "SKIP=${SKIP:-}"
    fi
  done <"${log}"
  if [[ ${status} -eq 0 ]]; then
    [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]] && cat "${log}"
    echo "PASS ${name}"
  else
    show_log "${log}"
    echo "--- failed hooks ---"
    grep -E 'Failed$' "${log}"
    echo "FAIL ${name}"
    FAILED+=("${name}")
  fi
  rm -f "${log}"
}
skip_step() {
  echo "SKIP $1 ($2)"
  SKIPPED+=("$1")
}
only_png_checksum_failures() {
  uv run --locked python .github/scripts/check_summary.py png-only "$1"
}
run_pytest_step() {
  local name="$1"
  shift
  local log junit skipped status=0
  log="$(mktemp)"
  junit="$(mktemp)"
  echo "==> ${name}"
  "$@" --junit-xml="${junit}" >"${log}" 2>&1 || status=$?
  if [[ -s "${junit}" || ${status} -eq 0 ]]; then
    if skipped=$(uv run --locked python .github/scripts/check_summary.py skipped "${junit}"); then
      if [[ ${skipped} -gt 0 ]]; then
        echo "SKIP ${name} (${skipped} tests skipped)"
        SKIPPED_TESTS=$((SKIPPED_TESTS + skipped))
      fi
    else
      echo "Could not read the JUnit report for ${name}" >&2
      status=2
    fi
  fi
  if [[ ${status} -eq 0 ]]; then
    [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]] && cat "${log}"
    echo "PASS ${name}"
  elif [[ ${status} -eq 1 && "${PT_STRICT_PLOTS:-0}" != "1" ]] &&
    only_png_checksum_failures "${junit}"; then
    if [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]]; then
      cat "${log}"
    elif [[ "${CI:-}" == "true" ]]; then
      grep '^FAILED' "${log}"
    fi
    echo "WARN ${name} (only PNG checksum mismatches; expected outside the release container)"
    WARNED+=("${name}")
  else
    show_log "${log}"
    echo "FAIL ${name}"
    FAILED+=("${name}")
  fi
  rm -f "${log}" "${junit}"
}
if ! have uv; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi
run_pre_commit
if [[ "${MODE}" == "quick" ]]; then
  run_pytest_step "unit tests" uv run --locked pytest tests/unit --no-cov -q --tb=short
else
  run_pytest_step "standalone and unit tests" uv run --locked pytest tests/standalone/ tests/unit/ --no-cov -q --tb=short
fi
run_pytest_step "CI safeguard tests" uv run --locked pytest tests/ci --no-cov -q --tb=short -n "${PT_CHECK_WORKERS:-4}"
echo
echo "Summary: ${#FAILED[@]} failed, ${#WARNED[@]} warned, $((${#SKIPPED[@]} + SKIPPED_TESTS)) skipped"
[[ ${#WARNED[@]} -gt 0 ]] && printf 'WARN: %s\n' "${WARNED[@]}"
[[ ${#SKIPPED[@]} -gt 0 ]] && printf 'SKIP: %s\n' "${SKIPPED[@]}"
if [[ ${#FAILED[@]} -gt 0 ]]; then
  printf 'FAIL: %s\n' "${FAILED[@]}"
  exit 1
fi
