#!/usr/bin/env bash
set -euo pipefail

readonly TICKET='(CDI-)?[0-9]+'
readonly VERSION='v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
readonly DESCRIPTION='[A-Za-z0-9]+([_-][A-Za-z0-9]+)*'

PATTERN="^((improvement|bugfix|feature)/${TICKET}\.${DESCRIPTION}"
PATTERN+="|release/${VERSION}\.${TICKET}"
PATTERN+="|hotfix/${VERSION}\.${TICKET}\.${DESCRIPTION})$"
readonly PATTERN
readonly AGENT_PATTERN='^copilot/[A-Za-z0-9._/-]+$'

STRICT=0
case "${1:-}" in
"") ;;
--strict) STRICT=1 ;;
*)
  echo "usage: $0 [--strict]" >&2
  exit 2
  ;;
esac
readonly STRICT

branch="${BRANCH_NAME:-$(git rev-parse --abbrev-ref HEAD)}"

if [[ "${branch}" == 'HEAD' || "${branch}" == 'main' ]]; then
  exit 0
fi

if [[ "${branch}" =~ ${PATTERN} ]]; then
  exit 0
fi

if [[ "${STRICT}" -eq 0 && "${branch}" =~ ${AGENT_PATTERN} ]]; then
  echo "NOTE: '${branch}' is a Copilot branch; rename it before the Bitbucket handoff." >&2
  exit 0
fi

echo "ERROR: Invalid branch name: '${branch}'" >&2
printf '%s\n' \
  'Expected one of these branch naming patterns:' \
  ' improvement/<id>.<description>' \
  ' bugfix/<id>.<description>' \
  ' feature/<id>.<description>' \
  ' release/v<major>.<minor>.<patch>.<id>' \
  ' hotfix/v<major>.<minor>.<patch>.<id>.<description>' \
  '' \
  '<id> is a GitHub issue number (123) or a CDI ticket (CDI-123).' \
  'Descriptions use letters and digits, separated by single underscores or hyphens.' \
  'Examples: feature/CDI-123.add_login_page, bugfix/45.fix-parser' \
  '' \
  'copilot/<name> branches pass local commits but not the Bitbucket handoff.' >&2
exit 1
