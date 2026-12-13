#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
base="${RUNNER_TEMP:?}/base"
mkdir -p "$base"
git archive HEAD Dockerfile pyproject.toml uv.lock apptainer.def README.md src | tar -x -C "$stage"
builder="$PWD/deployment/bamboo/01-build-setup/05.build_apptainer_image.sh"
cd "$stage"
bash "$builder" toolkit.sif "$base"
sudo chown "$(id -u):$(id -g)" toolkit.sif
mv toolkit.sif "$RUNNER_TEMP/"
