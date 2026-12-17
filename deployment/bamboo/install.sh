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
script="$DEPLOYMENT_ROOT/precision_toolkit/deploy/$version/deploy.py"
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && ! -d $script ]] || exit 1
response=''
tmp=''
trap 'rm -f "$response" "$tmp"' EXIT
response=$(mktemp "$DEPLOYMENT_ROOT/.deploy-response.XXXXXXXX")
curl -fsSL --proto '=https' --retry 3 --url \
  "https://api.github.com/repos/easygsea/precision_toolkit/contents/deployment/deploy.py?ref=v$version" \
  -o "$response"
sha=$(jq -er '.sha | select(test("^[0-9a-f]{40}$"))' "$response")
matches_github() {
  [[ -f $1 && ! -L $1 && -s $1 && $(git hash-object --no-filters "$1") == "$sha" ]]
}
if ! matches_github "$script"; then
  mkdir -p "${script%/*}"
  tmp=$(mktemp "$script.XXXXXXXX")
  jq -er '.content' "$response" | base64 --decode >"$tmp"
  matches_github "$tmp" || {
    echo 'deploy.py SHA mismatch' >&2
    exit 1
  }
  chmod 444 "$tmp"
  mv -f "$tmp" "$script"
fi
"$UV_PYTHON" "$script" install
