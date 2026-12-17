#!/usr/bin/env bash
# shellcheck disable=SC2016
set -euo pipefail
tag='v${bamboo.SCRIPT_VERSION}'
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
curl -fsSL --proto '=https' --retry 3 --url \
  "https://api.github.com/repos/easygsea/precision_toolkit/contents/deployment/deploy.py?ref=$tag" \
  -o 'deploy-${bamboo.buildNumber}.json'
