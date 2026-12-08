#!/usr/bin/env bash
set -euo pipefail

readonly TICKET='(CDI-)?[0-9]+'
readonly VERSION='v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
readonly DESCRIPTION='[A-Za-z0-9]+([_-][A-Za-z0-9]+)*'

PATTERN="^((improvement|bugfix|feature)/${TICKET}\.${DESCRIPTION}"
PATTERN+="|release/${VERSION}\.${TICKET}"
PATTERN+="|hotfix/${VERSION}\.${TICKET}\.${DESCRIPTION}"
PATTERN+="|copilot/[A-Za-z0-9._/-]+)$"
readonly PATTERN

if [[ $# -ne 0 ]]; then
  echo "usage: $0" >&2
  exit 2
fi

branch="${BRANCH_NAME:-$(git rev-parse --abbrev-ref HEAD)}"

if [[ "${branch}" == 'HEAD' || "${branch}" == 'main' ]]; then
  exit 0
fi

if [[ "${branch}" =~ ${PATTERN} ]]; then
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
  ' copilot/<name> (Copilot cloud agent)' \
  '' \
  '<id> is a GitHub issue number (123) or a CDI ticket (CDI-123).' \
  'Descriptions use letters and digits, separated by single underscores or hyphens.' \
  'Examples: feature/CDI-123.add_login_page, bugfix/45.fix-parser' >&2
exit 1
