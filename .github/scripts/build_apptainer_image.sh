#!/usr/bin/env bash

set -euxo pipefail

# Ignore only the version line following the toolkit name.
CONFIG_HASH=$(
  {
    cat Dockerfile src/happy_indel_bins.py "${BASH_SOURCE[0]}"
    sed '/^name = "precision-toolkit"$/ { n; /^version = /d; }' pyproject.toml uv.lock
  } | sha256sum | cut -d' ' -f1
)
if [[ $1 == --base-key ]]; then
  echo "$CONFIG_HASH"
  exit 0
fi

IMAGE_NAME="$1"
BASE_IMAGE_ROOT="$2"

chmod -R a+rx "$PWD"
rm -rfv "${IMAGE_NAME}"

DOCKER_TAG="precision_toolkit:${CONFIG_HASH}"
BASE_IMAGE="${BASE_IMAGE_ROOT}/${CONFIG_HASH}_base.sif"

build_sif() {
  while sleep 60; do echo "Still building..."; done &
  local pid=$!
  sudo apptainer build "$@"
  kill "$pid" || true
}

if [[ ! -f "${BASE_IMAGE}" ]]; then
  if ! docker image inspect "${DOCKER_TAG}" &>/dev/null; then
    sed -i '/^# Install project source/,/^    rm -rf dist\/ \/root\/.cache$/d' Dockerfile
    echo "Building Docker image..."
    docker build -t "${DOCKER_TAG}" -f ./Dockerfile .
  fi

  echo "Building base Apptainer image..."
  build_sif "${BASE_IMAGE}.tmp.sif" "docker-daemon://${DOCKER_TAG}"
  mv "${BASE_IMAGE}.tmp.sif" "${BASE_IMAGE}"
fi

[[ ${3:-} != --base-only ]] || exit 0

# Point .def at the correct base SIF
sed -i "s|^From:.*|From: ${BASE_IMAGE}|" apptainer.def

echo "Building Apptainer image..."
build_sif "${IMAGE_NAME}" apptainer.def
