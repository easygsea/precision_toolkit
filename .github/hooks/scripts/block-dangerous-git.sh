#!/usr/bin/env bash

set -euo pipefail

deny() {
  jq -cn --arg reason "BLOCKED: $1" \
    '{permissionDecision: "deny", permissionDecisionReason: $reason}' 2>/dev/null ||
    printf '%s\n' '{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: Git safety hook could not evaluate this shell command."}'
  exit 0
}

(($# == 0)) || deny "Git safety hook received unexpected arguments: $*."

INPUT=$(cat)
[[ -n $INPUT ]] || deny "Git safety hook received an invalid shell-command payload."
if ! COMMAND=$(printf '%s' "$INPUT" | jq -er '
  if (.tool_input | type) == "object" then
    .tool_input.command
  elif (.toolArgs | type) == "string" then
    (.toolArgs | fromjson).command
  else
    error("missing shell command")
  end
' 2>/dev/null); then
  deny "Git safety hook received an invalid shell-command payload."
fi

block() {
  deny "'$COMMAND' $1. The user has prevented you from doing this."
}

tokens_of() {
  local parsed
  if parsed=$(printf '%s\n' "$1" | xargs printf '%s\n' 2>/dev/null); then
    printf '%s\n' "$parsed"
  else
    printf '%s\n' "$1" | tr -d "\"'" | tr -s ' \t' '\n'
  fi
}

is_pathspec_all() {
  case "$1" in
  . | ./ | :/ | '*' | :) return 0 ;;
  esac
  return 1
}

short_flags_include() {
  local token="$1" flag="$2" stop="${3:-}" i char
  [[ "$token" == -[!-]* ]] || return 1
  for ((i = 1; i < ${#token}; i++)); do
    char="${token:i:1}"
    [[ -n "$stop" && "$stop" == *"$char"* ]] && return 1
    [[ "$char" == "$flag" ]] && return 0
  done
  return 1
}

check_git() {
  local -a args=("$@")
  local n=${#args[@]} i=0 sub token
  while ((i < n)); do
    case "${args[i]}" in
    -C | -c | --git-dir | --work-tree | --namespace | --exec-path) i=$((i + 2)) ;;
    -*) i=$((i + 1)) ;;
    *) break ;;
    esac
  done
  ((i < n)) || return 0
  sub="${args[i]}"
  local -a rest=("${args[@]:i+1}")

  local staged=0 worktree=0 all_paths=0 delete=0 force=0 hard=0 skip_next=0
  for token in ${rest[@]+"${rest[@]}"}; do
    if ((skip_next)); then
      skip_next=0
      continue
    fi
    [[ "$token" == "--no-verify" ]] && block "skips Git hooks with --no-verify"
    case "$token" in
    --staged | -S) staged=1 ;;
    --worktree | -W) worktree=1 ;;
    --delete) delete=1 ;;
    --force) force=1 ;;
    --hard) hard=1 ;;
    # For restore and checkout, -m means --merge and takes no value.
    -m) [[ "$sub" == restore || "$sub" == checkout ]] || skip_next=1 ;;
    -F | --message | --file) skip_next=1 ;;
    esac
    is_pathspec_all "$token" && all_paths=1
    if [[ "$sub" == "commit" ]] && short_flags_include "$token" n mFCct; then
      block "skips Git hooks with -n"
    fi
    short_flags_include "$token" f && force=1
    short_flags_include "$token" d && delete=1
    short_flags_include "$token" D && delete=1 && force=1
  done

  case "$sub" in
  push) block "pushes to a remote" ;;
  reset) ((hard)) && block "discards changes with reset --hard" ;;
  clean) ((force)) && block "deletes untracked files" ;;
  branch) ((delete && force)) && block "force-deletes a branch" ;;
  checkout) ((all_paths || force)) && block "discards working-tree changes" ;;
  restore) ((all_paths)) && ! ((staged && ! worktree)) && block "discards working-tree changes" ;;
  stash)
    case "${rest[0]:-}" in
    clear | drop) block "deletes stashed changes" ;;
    esac
    ;;
  esac
  return 0
}

# Succeeds when a command word runs Git: git, or git.exe on Windows, in any letter
# case, since PowerShell and case-insensitive file systems resolve them all.
is_git() {
  local name
  name=$(printf '%s' "${1##*/}" | tr '[:upper:]' '[:lower:]')
  [[ "$name" == git || "$name" == git.exe ]]
}

check_command() {
  local segment line token
  local -a tokens
  while IFS= read -r segment; do
    tokens=()
    while IFS= read -r line; do
      [[ -n "$line" ]] && tokens+=("$line")
    done < <(tokens_of "$segment")
    local n=${#tokens[@]} i previous=""
    for ((i = 0; i < n; i++)); do
      token="${tokens[i]}"
      if { [[ "$previous" == "eval" ]] || short_flags_include "$previous" c; } &&
        [[ "$token" == *[[:space:]]* ]]; then
        check_command "$token"
      elif is_git "$token"; then
        check_git "${tokens[@]:i+1}"
        break
      fi
      previous="$token"
    done
  done <<<"${1//[;&|()\`]/$'\n'}"
}

# PowerShell separates paths with backslashes and escapes characters with backticks.
TOOL=$(printf '%s' "$INPUT" | jq -r '.toolName // .tool_name // ""' 2>/dev/null || true)
if [[ "$TOOL" == powershell ]]; then
  COMMAND=${COMMAND//\\//}
  COMMAND=${COMMAND//\`/}
fi

check_command "${COMMAND//\\$'\n'/}"
exit 0
