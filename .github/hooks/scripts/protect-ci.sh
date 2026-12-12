#!/bin/bash
set -euo pipefail

deny() {
  jq -cn --arg reason "BLOCKED: $1" \
    '{permissionDecision: "deny", permissionDecisionReason: $reason}' 2>/dev/null ||
    printf '%s\n' '{"permissionDecision":"deny","permissionDecisionReason":"BLOCKED: CI protection hook could not evaluate this request."}'
  exit 0
}

INPUT=$(cat)
if ! TARGET=$(printf '%s' "$INPUT" | jq -ner '
  input
  | (if (.tool_input | type) == "object" then .tool_input
   elif (.toolArgs | type) == "string" then (.toolArgs | fromjson)
   else error("missing tool arguments") end)
  | (.command // .path // .file_path // .filePath // "")
' 2>/dev/null); then
  deny "CI protection hook received an invalid payload."
fi
TOOL=$(printf '%s' "$INPUT" | jq -r '.toolName // .tool_name // ""')

# Protected paths (the CODEOWNERS entries), matched as whole path components so a
# directory is protected with or without a trailing slash.
PROTECTED_REGEX="(^|[^A-Za-z0-9_.-])(\.github/(workflows|hooks|agents|actions|scripts)|\.github/(CODEOWNERS|copilot-instructions\.md)|AGENTS\.md|deployment/bamboo|\.pre-commit|\.pre-commit-config\.yaml|\.semgrep|commit-message\.yaml|src/(check|test_image|run_workflow_tests)\.sh)(\$|[^A-Za-z0-9_.-])"
# Directories that contain protected paths, named themselves or by a glob.
ANCESTOR_REGEX="(^|[^A-Za-z0-9_.-])(\.github|src|deployment)/?\*?(\$|[^A-Za-z0-9_./*-])"
# Removes one "dir/../" so that the path that follows it is checked as written.
DOTDOT_REGEX='(^|.*[^A-Za-z0-9_.-])([A-Za-z0-9_-][A-Za-z0-9_.-]*|\.[A-Za-z0-9_-][A-Za-z0-9_.-]*)/\.\./(.*)$'

# Joins backslash-newline continuations and collapses "/./", "//" and "dir/../",
# so that equivalent spellings of a protected path are recognized.
normalize() {
  local s=${1//\\$'\n'/} old=''
  while [[ "$s" != "$old" ]]; do
    old=$s
    s=${s//\/.\//\/}
    s=${s//\/\//\/}
    if [[ "$s" =~ $DOTDOT_REGEX ]]; then
      s="${BASH_REMATCH[1]}${BASH_REMATCH[3]}"
    fi
  done
  printf '%s' "$s"
}

# Prints each simple command of a shell line, NUL-terminated, after a flag: W when
# the command redirects output to a file, - otherwise. Splits on unquoted ; & | ( )
# ` and newlines.
split_commands() {
  local s=$1 n=${#1} i=0 ch quote='' cur='' write=-
  while ((i < n)); do
    ch=${s:i:1}
    if [[ -n "$quote" ]]; then
      cur+=$ch
      if [[ "$ch" == "$quote" ]]; then
        quote=
      elif [[ "$quote" == '"' && "$ch" == "\\" ]]; then
        i=$((i + 1))
        cur+=${s:i:1}
      fi
    else
      case "$ch" in
      \' | \")
        quote=$ch
        cur+=$ch
        ;;
      \\)
        i=$((i + 1))
        cur+=$ch${s:i:1}
        ;;
      ';' | '&' | '|' | '(' | ')' | '`' | $'\n')
        printf '%s%s\0' "$write" "$cur"
        cur=
        write=-
        ;;
      '>')
        cur+=$ch
        while [[ "${s:i+1:1}" == '>' || "${s:i+1:1}" == '|' ]]; do
          i=$((i + 1))
          cur+=${s:i:1}
        done
        if [[ "${s:i+1:1}" == '&' ]]; then
          i=$((i + 1))
          cur+='&'
          [[ "${s:i+1:1}" == [0-9-] ]] || write=W
        else
          local rest=${s:i+1}
          rest=${rest#"${rest%%[! ]*}"}
          [[ "$rest" == /dev/null && "${rest:9:1}" != [A-Za-z0-9_.-] ]] || write=W
        fi
        ;;
      *) cur+=$ch ;;
      esac
    fi
    i=$((i + 1))
  done
  printf '%s%s\0' "$write" "$cur"
}

tokens_of() {
  local parsed
  if parsed=$(printf '%s\n' "$1" | xargs printf '%s\n' 2>/dev/null); then
    printf '%s\n' "$parsed"
  else
    printf '%s\n' "$1" | tr -d "\"'" | tr -s ' \t' '\n'
  fi
}

# Prints the words of a shell line as the shell reads them, with quotes and backslash
# escapes removed and ANSI-C $'...' strings decoded, then normalized, so that a quoted
# or escaped spelling of a protected path is recognized. PowerShell escapes with a
# backtick instead.
shell_text() {
  local s=$1
  [[ "$TOOL" == powershell ]] && s=${s//\`/}
  while [[ "$s" =~ ^(.*)\$\'([^\']*)\'(.*)$ ]]; do
    s="${BASH_REMATCH[1]}'$(printf '%b' "${BASH_REMATCH[2]//%/%%}")'${BASH_REMATCH[3]}"
  done
  s=${s//\$\"/\"}
  normalize "$(tokens_of "$s" | tr '\n' ' ')"
}

# Succeeds when text names a protected path, or a directory that holds one with
# "ancestor", as written or as the shell reads it.
names_protected() {
  local regex=$PROTECTED_REGEX plain
  [[ "${2:-}" == ancestor ]] && regex=$ANCESTOR_REGEX
  [[ "$1" =~ $regex ]] && return 0
  plain=$(shell_text "$1")
  [[ "$plain" =~ $regex ]]
}

# Succeeds when a git option writes a file (--output) or runs another program
# (configuration set with -c, an external diff, or a pager given to git grep).
git_option_writes() {
  local arg
  for arg in "$@"; do
    case "$arg" in
    -c | --config-env | --config-env=* | --output | --output=* | --ext-diff | -O* | --open-files-in-pager*) return 0 ;;
    esac
  done
  return 1
}

# Succeeds when git runs a subcommand that only reads the repository.
git_reads() {
  git_option_writes "$@" && return 1
  while (($#)); do
    case "$1" in
    -C | --git-dir | --work-tree | --namespace) shift 2 || return 1 ;;
    -*) shift ;;
    *) break ;;
    esac
  done
  case "${1:-}" in
  status | diff | log | show | blame | grep | ls-files | ls-tree | cat-file | rev-parse | shortlog | describe) return 0 ;;
  esac
  return 1
}

# Succeeds when xxd has at most an input file, so it writes no output file.
xxd_reads() {
  local operands=0
  while (($#)); do
    case "$1" in
    -c | -cols | -g | -groupsize | -l | -len | -n | -name | -o | -offset | -s | -seek) shift 2 || return 1 ;;
    -?*) shift ;;
    *) operands=$((operands + 1)) && shift ;;
    esac
  done
  ((operands <= 1))
}

# Succeeds when a shell or interpreter runs code that it reads from standard input.
runs_stdin() {
  case "${1##*/}" in
  bash | sh | zsh | dash | ksh | python | python3 | python3.* | ruby | node | source | .) shift ;;
  *) return 1 ;;
  esac
  while (($#)); do
    case "$1" in
    - | -s | /dev/stdin) return 0 ;;
    -*) shift ;;
    *) return 1 ;;
    esac
  done
  return 0
}

# Succeeds when an option makes an otherwise read-only command write a file or
# run another program.
reader_option_writes() {
  local name=$1 arg
  shift
  for arg in "$@"; do
    case "$name:$arg" in
    tree:-o* | tree:-[!-]*o* | less:-[oO]* | less:-[!-]*[oO]* | less:--log-file* | less:--LOG-FILE* | rg:--pre | rg:--pre=*) return 0 ;;
    esac
  done
  return 1
}

# Succeeds when an interpreter's first operand is a protected script, so the
# command runs that script rather than code that names it.
runs_protected_script() {
  while (($#)); do
    case "$1" in
    - | -c | -e | -m) return 1 ;;
    -*) shift ;;
    *) [[ "$1" =~ $PROTECTED_REGEX ]] && return 0 || return 1 ;;
    esac
  done
  return 1
}

# Strips the options of "uv run" and prints the command it runs.
uv_run_command() {
  [[ "${1:-}" == run ]] || return 1
  shift
  while (($#)); do
    case "$1" in
    --with | --with-editable | --with-requirements | --group | --only-group | --no-group | --extra | --package | --python | -p | --directory | --project | --env-file | --index) shift 2 || return 1 ;;
    --) shift && break ;;
    -*) shift ;;
    *) break ;;
    esac
  done
  (($#)) && printf '%s\n' "$@"
}

# Succeeds when a command that names a protected path only reads it or runs it.
reads_or_runs() {
  local name=${1##*/} sub
  local -a inner=()
  [[ "$1" =~ $PROTECTED_REGEX ]] && return 0
  case "$name" in
  cat | head | tail | more | grep | egrep | fgrep | wc | diff | cmp | ls | stat | file | nl | od | hexdump | md5 | md5sum | shasum | sha1sum | sha256sum | readlink | realpath | basename | dirname | test | '[' | '[[' | ']]' | '}' | fi | done | true | false | echo | printf | cd | pwd | which | type | shellcheck | actionlint | yamllint | jq | cut | column)
    return 0
    ;;
  # PowerShell cmdlets that only read; the tool's commands match case-insensitively.
  get-content | gc | select-string | sls | get-childitem | gci | dir | get-item | gi | test-path | resolve-path | get-filehash | measure-object | select-object | where-object | sort-object | format-list | format-table | out-string | write-output | write-host | get-location | set-location)
    return 0
    ;;
  less | rg | tree) shift && ! reader_option_writes "$name" "$@" ;;
  xxd) shift && xxd_reads "$@" ;;
  git) shift && git_reads "$@" ;;
  python | python3 | python3.* | bash | sh | zsh | dash) shift && runs_protected_script "$@" ;;
  uv)
    shift
    while IFS= read -r sub; do
      inner+=("$sub")
    done < <(uv_run_command "$@" || true)
    ((${#inner[@]})) && reads_or_runs "${inner[@]}"
    ;;
  *) return 1 ;;
  esac
}

# Succeeds when a command can delete, move, overwrite or rewrite its operands.
destructive() {
  local name=${1##*/} arg sub
  local -a inner=()
  shift
  for arg in "$@"; do
    # pytest empties its --basetemp directory before a run.
    [[ "$arg" == --basetemp || "$arg" == --basetemp=* ]] && return 0
  done
  case "$name" in
  rm | rmdir | unlink | mv | cp | rsync | find | chmod | chown | chgrp | ln | truncate | shred | install | dd | tar | unzip | patch | tee | touch | sed | awk | perl | xargs | parallel | pwsh | powershell | powershell.exe)
    return 0
    ;;
  git)
    git_option_writes "$@" && return 0
    while (($#)); do
      case "$1" in
      -C | --git-dir | --work-tree | --namespace) shift 2 || return 0 ;;
      -*) shift ;;
      *) break ;;
      esac
    done
    case "${1:-}" in
    rm | mv | checkout | restore | clean | reset | stash | apply | am) return 0 ;;
    esac
    ;;
  python | python3 | python3.* | ruby | node)
    for arg in "$@"; do
      [[ "$arg" == -c || "$arg" == -e || "$arg" == - ]] && return 0
    done
    ;;
  uv)
    while IFS= read -r sub; do
      inner+=("$sub")
    done < <(uv_run_command "$@" || true)
    ((${#inner[@]})) && destructive "${inner[@]}" && return 0
    ;;
  esac
  return 1
}

check_command() {
  local entry
  while IFS= read -r -d '' entry; do
    check_segment "${entry:0:1}" "${entry:1}"
  done < <(split_commands "$1")
}

check_segment() {
  local write=$1 body=$2 names=0 near=0 token i=0 c_flag=0
  local -a tokens=()
  names_protected "$body" && names=1
  names_protected "$body" ancestor && near=1
  ((names || near || POWERSHELL_NEAR || DATA_FLOW)) || return 0

  while IFS= read -r token; do
    if [[ -n "$token" ]]; then
      tokens+=("$token")
    fi
  done < <(tokens_of "$body")
  while ((i < ${#tokens[@]})); do
    token=${tokens[i]}
    case "$token" in
    sudo | env | command | exec | nohup | time | '!' | '{' | then | do | else | if | elif | while | until) i=$((i + 1)) ;;
    *)
      if [[ "$token" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
        i=$((i + 1))
      else
        break
      fi
      ;;
    esac
  done
  ((i < ${#tokens[@]})) || return 0
  local -a cmd=("${tokens[@]:i}")

  # A nested shell is checked as the command line it runs.
  case "${cmd[0]##*/}" in
  eval)
    check_command "${cmd[*]:1}"
    return 0
    ;;
  bash | sh | zsh | dash | ksh)
    for ((i = 1; i < ${#cmd[@]}; i++)); do
      token=${cmd[i]}
      [[ "$token" == -* ]] || break
      [[ "$token" != --* && "$token" == *c* ]] && c_flag=1
    done
    if ((c_flag)); then
      check_command "${cmd[*]:i}"
      return 0
    fi
    ;;
  esac

  # Paths named elsewhere on the line can reach this command through a pipe or a
  # command substitution, so it must neither change files nor run code from stdin.
  # tee is let through: it writes only the files it names, which are checked here.
  if ((DATA_FLOW)) && [[ "${cmd[0]##*/}" != tee ]] && { destructive "${cmd[@]}" || runs_stdin "${cmd[@]}"; }; then
    deny "command receives protected CI paths through a pipe or command substitution and may modify them. Run it without the pipe or substitution; CI changes must be made by a human."
  fi
  ((names || near || POWERSHELL_NEAR)) || return 0

  if ((names || POWERSHELL_NEAR)); then
    if [[ "$write" == W ]]; then
      deny "command writes to protected CI files. CI changes must be made by a human."
    fi
    if [[ "$body" == *"\$("* || "$body" == *'`'* ]]; then
      deny "command substitution next to protected CI files. CI changes must be made by a human."
    fi
    reads_or_runs "${cmd[@]}" ||
      deny "command may modify protected CI files. Only reading or running them is allowed; CI changes must be made by a human."
  elif destructive "${cmd[@]}"; then
    deny "command may modify a directory that holds protected CI files. CI changes must be made by a human."
  fi
  return 0
}

# PowerShell is checked with the shell parser above, but it has no list of
# destructive cmdlets: once a command line names a protected path or a directory that
# holds one, every command in it, piped ones included, must only read or run.
POWERSHELL_NEAR=0
# Set when a shell line names a protected path or a directory that holds one and also
# passes output on through a pipe or a command substitution.
DATA_FLOW=0
PIPE_REGEX='(^|[^|])[|]([^|]|$)'
SUBSTITUTION_REGEX='[$<][(]|`'
if [[ "$TOOL" == powershell ]]; then
  shopt -s nocasematch
  TARGET=${TARGET//\\//}
fi
TARGET=$(normalize "$TARGET")
case "$TOOL" in
bash | Bash)
  if { names_protected "$TARGET" || names_protected "$TARGET" ancestor; } &&
    [[ "$TARGET" =~ $PIPE_REGEX || "$TARGET" =~ $SUBSTITUTION_REGEX ]]; then
    DATA_FLOW=1
  fi
  check_command "$TARGET"
  ;;
powershell)
  { names_protected "$TARGET" || names_protected "$TARGET" ancestor; } && POWERSHELL_NEAR=1
  check_command "$TARGET"
  ;;
*)
  if [[ "$TARGET" =~ $PROTECTED_REGEX ]]; then
    deny "'$TARGET' is a protected CI file. CI changes must be made by a human."
  fi
  ;;
esac
exit 0
