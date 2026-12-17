#!/usr/bin/env bash
# shellcheck disable=SC2016
: <<'BAMBOO_CONFIG_DOC'
Task type: SSH Task
Hosts: ${bamboo.HOST}
Authentication type: Username and password
Username: ${bamboo.USER}
Password: ${bamboo.PASSWORD}
BAMBOO_CONFIG_DOC
set -euo pipefail
export DEPLOYMENT_ROOT='${bamboo.DEPLOYMENT_ROOT}' UV_PYTHON='${bamboo.PYTHON_EXECUTABLE}'
version='${bamboo.SCRIPT_VERSION}'
incoming="$DEPLOYMENT_ROOT/"'deploy-${bamboo.buildNumber}.json'
tmp=''
trap 'rm -f "$incoming" "$tmp"' EXIT
script="$DEPLOYMENT_ROOT/precision_toolkit/deploy/$version/deploy.py"
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ! -d $script ]] || exit 1
sha=$(jq -er '.sha | select(test("^[0-9a-f]{40}$"))' "$incoming")
matches_github() {
  [[ -f $1 && ! -L $1 && -s $1 && $(git hash-object --no-filters "$1") == "$sha" ]]
}
if ! matches_github "$script"; then
  mkdir -p "${script%/*}"
  tmp=$(mktemp "$script.XXXXXXXX")
  jq -er '.content' "$incoming" | base64 --decode >"$tmp"
  matches_github "$tmp" || {
    echo 'deploy.py SHA mismatch' >&2
    exit 1
  }
  chmod 444 "$tmp"
  mv -f "$tmp" "$script"
fi
"$UV_PYTHON" "$script" install
