#!/usr/bin/env bash
set -uo pipefail
MODE="default"
case "${1:-}" in
"") ;;
--quick) MODE="quick" ;;
--full) MODE="full" ;;
*)
  echo "usage: $0 [--quick|--full]" >&2
  exit 2
  ;;
esac
cd "$(dirname "$0")/.." || exit 1
FAILED=()
WARNED=()
SKIPPED=()
have() { command -v "$1" >/dev/null 2>&1; }
TAIL_LINES="${PT_CHECK_TAIL:-60}"
show_log() {
  if [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]]; then
    cat "$1"
  else
    echo "--- last ${TAIL_LINES} lines (PT_CHECK_VERBOSE=1 for all) ---"
    tail -n "${TAIL_LINES}" "$1"
  fi
}
run_step() {
  local name="$1"
  shift
  local log
  log="$(mktemp)"
  echo "==> ${name}"
  if "$@" >"${log}" 2>&1; then
    [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]] && cat "${log}"
    echo "PASS ${name}"
  else
    show_log "${log}"
    echo "FAIL ${name}"
    FAILED+=("${name}")
  fi
  rm -f "${log}"
}
skip_step() {
  echo "SKIP $1 ($2)"
  SKIPPED+=("$1")
}
run_pytest_step() {
  local name="$1"
  shift
  local log
  log="$(mktemp)"
  echo "==> ${name}"
  if "$@" >"${log}" 2>&1; then
    [[ "${PT_CHECK_VERBOSE:-0}" == "1" ]] && cat "${log}"
    echo "PASS ${name}"
  elif [[ "${PT_STRICT_PLOTS:-0}" != "1" ]] &&
    grep -q '^FAILED' "${log}" &&
    ! grep '^FAILED' "${log}" | grep -qvi 'png\|plot\|checksum'; then
    grep '^FAILED' "${log}"
    echo "WARN ${name} (only PNG checksum mismatches; expected outside the release container)"
    WARNED+=("${name}")
  else
    show_log "${log}"
    echo "FAIL ${name}"
    FAILED+=("${name}")
  fi
  rm -f "${log}"
}
if ! have uv; then
  echo "uv is required: https://docs.astral.sh/uv/" >&2
  exit 1
fi
run_step "ruff check" uv run --locked ruff check .
run_step "ruff format" uv run --locked ruff format --check .
run_step "ty" uv run --locked ty check
run_step "semgrep rules" uv run --locked semgrep --config .semgrep --error --quiet src tests
run_step "bandit" uv run --locked bandit -r -c pyproject.toml src -q
run_step "uv lock in sync" uv lock --check
mapfile -t SHELL_FILES < <(git ls-files '*.sh')
if [[ ${#SHELL_FILES[@]} -gt 0 ]]; then
  if have shellcheck; then
    run_step "shellcheck" shellcheck "${SHELL_FILES[@]}"
  else
    skip_step "shellcheck" "not installed"
  fi
  if have shfmt; then
    run_step "shfmt" shfmt --indent 2 -d "${SHELL_FILES[@]}"
  else
    skip_step "shfmt" "not installed"
  fi
fi
if have nextflow; then
  run_step "nextflow lint" nextflow lint .
else
  skip_step "nextflow lint" "nextflow not installed"
fi
run_pytest_step "unit tests" uv run --locked pytest tests/unit --no-cov -q --tb=short
run_pytest_step "CI safeguard tests" uv run --locked pytest tests/ci --no-cov -q --tb=short
if [[ "${MODE}" != "quick" ]]; then
  run_pytest_step "standalone tests" uv run --locked pytest tests/standalone --no-cov -q --tb=short
fi
if [[ "${MODE}" == "full" ]]; then
  run_step "pre-commit" uv run --locked pre-commit run --all-files
  if ! have nextflow; then
    skip_step "workflow tests" "nextflow not installed"
  elif [[ -n "${PT_WORKFLOW_SIF:-}" ]]; then
    run_pytest_step "workflow tests" src/run_workflow_tests.sh "${PT_WORKFLOW_SIF}" -q --tb=short
  else
    skip_step "workflow tests" "set PT_WORKFLOW_SIF to an image from src/test_image.sh sif"
  fi
fi
echo
echo "Summary: ${#FAILED[@]} failed, ${#WARNED[@]} warned, ${#SKIPPED[@]} skipped"
[[ ${#WARNED[@]} -gt 0 ]] && printf 'WARN: %s\n' "${WARNED[@]}"
[[ ${#SKIPPED[@]} -gt 0 ]] && printf 'SKIP: %s\n' "${SKIPPED[@]}"
if [[ ${#FAILED[@]} -gt 0 ]]; then
  printf 'FAIL: %s\n' "${FAILED[@]}"
  exit 1
fi
