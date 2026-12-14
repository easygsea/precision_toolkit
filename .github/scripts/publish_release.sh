#!/usr/bin/env bash
set -euo pipefail
cd "$RUNNER_TEMP"
repository=easygsea/precision_toolkit
image="oras://ghcr.io/$repository:$GITHUB_REF_NAME"
fetch_manifest() {
  local token
  token=$(curl -fsS -u "$APPTAINER_DOCKER_USERNAME:$APPTAINER_DOCKER_PASSWORD" \
    "https://ghcr.io/token?service=ghcr.io&scope=repository:$repository:pull,push" |
    jq -er '.token | strings | select(length > 0)')
  status=$(curl -sS -o manifest -w '%{http_code}' \
    -H "Authorization: Bearer $token" \
    -H 'Accept: application/vnd.oci.image.manifest.v1+json, application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json' \
    "https://ghcr.io/v2/$repository/manifests/$GITHUB_REF_NAME")
}
fetch_manifest
missing='.errors | length == 1 and (.[0].code == "MANIFEST_UNKNOWN" or .[0].code == "NAME_UNKNOWN")'
if [[ $status != 404 ]] || ! jq -e "$missing" manifest >/dev/null; then
  echo "Refusing to overwrite $image: manifest exists or lookup failed (HTTP $status)" >&2
  exit 1
fi
apptainer push precision_toolkit.sif "$image"
fetch_manifest
[[ $status == 200 ]] || { echo "Cannot read $image (HTTP $status)" >&2 && exit 1; }
digest=$(sha256sum manifest)
echo "Published $image manifest digest: sha256:${digest%% *}" >>"$GITHUB_STEP_SUMMARY"
