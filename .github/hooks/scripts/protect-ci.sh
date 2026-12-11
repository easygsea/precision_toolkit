#!/bin/bash
set -euo pipefail
INPUT=$(cat)
PROTECTED_REGEX="(^|[[:space:]/\"'])(\.github/(workflows|hooks|agents)/|\.github/(CODEOWNERS|copilot-instructions\.md)|AGENTS\.md|deployment/bamboo/|\.pre-commit/|\.pre-commit-config\.yaml|\.semgrep/|commit-message\.yaml|src/check\.sh)"
WRITE_REGEX='(>|sed +(-[a-zA-Z]*i|--in-place)|tee |perl +-[a-zA-Z]*i|\b(mv|cp|rm|touch|chmod|truncate|install|ln|patch|dd)\b|git +(apply|checkout|restore|rm|mv|add|stash|am|cherry-pick|merge|rebase))'
if ! TARGET=$(printf '%s' "$INPUT" | jq -er '
  (if (.tool_input | type) == "object" then .tool_input
   elif (.toolArgs | type) == "string" then (.toolArgs | fromjson)
   else error("missing tool arguments") end)
  | (.command // .path // .file_path // .filePath // "")
'); then
  echo "BLOCKED: CI protection hook received an invalid payload." >&2
  exit 2
fi
TOOL=$(printf '%s' "$INPUT" | jq -r '.toolName // .tool_name // ""')
case "$TOOL" in
  bash | Bash | powershell)
    if echo "$TARGET" | grep -qE "$PROTECTED_REGEX" && echo "$TARGET" | grep -qE "$WRITE_REGEX"; then
      echo "BLOCKED: command modifies protected CI files. CI changes must be made by a human." >&2
      exit 2
    fi
    ;;
  *)
    if echo "$TARGET" | grep -qE "$PROTECTED_REGEX"; then
      echo "BLOCKED: '$TARGET' is a protected CI file. CI changes must be made by a human." >&2
      exit 2
    fi
    ;;
esac
exit 0
