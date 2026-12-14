#!/usr/bin/env bash
set -euo pipefail
if (($#)); then
  echo "usage: $0" >&2
  exit 2
fi

branch="${BRANCH_NAME:-$(git rev-parse --abbrev-ref HEAD)}"
number='(0|[1-9][0-9]*)'
version="v$number\.$number\.$number"
task='[0-9]+\.[A-Za-z0-9]+([_-][A-Za-z0-9]+)*'

[[ $branch == HEAD || $branch == main ]] && exit 0
[[ $branch =~ ^(feature|hotfix|improvement|copilot)/${version}[.]$task$ ]] && exit 0

echo "ERROR: Invalid branch name: '$branch'
Use (feature|hotfix|improvement|copilot)/vX.Y.Z.id.brief_description." >&2
exit 1
