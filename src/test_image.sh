#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
out=${RUNNER_TEMP:-"$HOME/.cache/precision_toolkit_image"}
if [[ -z ${RUNNER_TEMP:-} ]]; then
  (umask 077 && mkdir -p "$out")
  [[ ! -L $out && -O $out ]] || { echo "Refusing untrusted image cache: $out" >&2 && exit 1; }
  chmod 700 "$out"
fi
mkdir -p "$out/base"
inputs=(Dockerfile pyproject.toml uv.lock apptainer.def README.md src)
git diff --quiet HEAD -- "${inputs[@]}" ||
  echo "Building from HEAD: uncommitted changes are not in the image." >&2
git archive HEAD "${inputs[@]}" | tar -x -C "$stage"
builder="$PWD/.github/scripts/build_apptainer_image.sh"
cd "$stage"
bash "$builder" toolkit.sif "$out/base" "$@"
[[ ${1:-} != --base-only ]] || exit 0
sudo chown "$(id -u):$(id -g)" toolkit.sif
mv toolkit.sif "$out/precision_toolkit.sif"
echo "$out/precision_toolkit.sif"
