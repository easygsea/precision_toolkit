#!/usr/bin/env bash

set -euxo pipefail

IMAGE_NAME="$1"
BASE_IMAGE_ROOT="$2"

chmod -R a+rx "$PWD"
rm -rfv "${IMAGE_NAME}"

CONFIG_HASH=$(cat Dockerfile pyproject.toml uv.lock | sha256sum | cut -c1-16)
DOCKER_TAG="precision_toolkit:${CONFIG_HASH}"
BASE_IMAGE="${BASE_IMAGE_ROOT}/${CONFIG_HASH}_base.sif"

if [[ ! -f "${BASE_IMAGE}" ]]; then
  if ! docker image inspect "${DOCKER_TAG}" &>/dev/null; then
    sed -i '/^# Install project source/,/^    rm -rf dist\/ \/root\/.cache$/d' Dockerfile
    echo "Building Docker image..."
    docker build -t "${DOCKER_TAG}" -f ./Dockerfile .
  fi

  echo "Building base Apptainer image..."
  (while true; do
    echo "Still building..."
    sleep 60
  done) &
  KEEPALIVE_PID=$!
  sudo apptainer build "${BASE_IMAGE}" "docker-daemon://${DOCKER_TAG}"
  kill "${KEEPALIVE_PID}" || true
fi

# Point .def at the correct base SIF
sed -i "s|^From:.*|From: ${BASE_IMAGE}|" apptainer.def

echo "Building Apptainer image..."
(while true; do
  echo "Still building..."
  sleep 60
done) &
KEEPALIVE_PID=$!
sudo apptainer build "${IMAGE_NAME}" apptainer.def
kill "${KEEPALIVE_PID}" || true
