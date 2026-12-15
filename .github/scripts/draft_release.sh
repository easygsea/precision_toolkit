#!/usr/bin/env bash
set -euo pipefail

[[ $GITHUB_REF_NAME =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
[[ $SIF_SHA256 =~ ^[a-f0-9]{64}$ ]] || exit 1
[[ $(git rev-parse HEAD) == "$GITHUB_SHA" ]] || exit 1
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
source_file="$out/precision_toolkit.tar.gz"
manifest="$out/release-manifest.json"
git archive --format=tar.gz -o "$source_file" "$GITHUB_SHA"
digest=$(sha256sum "$source_file")
jq -n --arg version "${GITHUB_REF_NAME#v}" --arg commit "$GITHUB_SHA" \
  --arg source "${digest%% *}" --arg sif "$SIF_SHA256" \
  '{version:$version, commit:$commit, source_sha256:$source, sif_sha256:$sif}' >"$manifest"
gh release create "$GITHUB_REF_NAME" --verify-tag --draft --generate-notes "$source_file" "$manifest"
