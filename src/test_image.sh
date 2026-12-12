#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

CONFIG_HASH="$(cat Dockerfile pyproject.toml uv.lock | sha256sum | cut -c1-16)"
BASE_TAG="precision_toolkit:${CONFIG_HASH}"

STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT

require_base() {
  docker image inspect "${BASE_TAG}" >/dev/null 2>&1 || {
    echo "Base image ${BASE_TAG} is missing; run $0 base first." >&2
    exit 1
  }
}

build_base() {
  if docker image inspect "${BASE_TAG}" >/dev/null 2>&1; then
    echo "Base image ${BASE_TAG} already present."
    return
  fi
  sed '/^# Install project source/,/^    rm -rf dist\/ \/root\/.cache$/d' Dockerfile >"${STAGE}/Dockerfile"
  if grep -q 'COPY src/' "${STAGE}/Dockerfile"; then
    echo "Could not strip the project-source block from Dockerfile." >&2
    exit 1
  fi
  cp pyproject.toml uv.lock "${STAGE}/"
  docker build -t "${BASE_TAG}" "${STAGE}"
}

build_sif() {
  local out="${1:?usage: $0 sif OUT}"
  require_base
  local base_sif="${STAGE}/base.sif"
  sudo apptainer build "${base_sif}" "docker-daemon://${BASE_TAG}"
  sed "s|^From:.*|From: ${base_sif}|" apptainer.def >"${STAGE}/apptainer.def"
  sudo apptainer build "${out}" "${STAGE}/apptainer.def"
  sudo chown "$(id -u):$(id -g)" "${out}"
  sudo rm -f "${base_sif}"
}

case "${1:-}" in
tag) echo "${BASE_TAG}" ;;
base) build_base ;;
sif) build_sif "${2:-}" ;;
*)
  echo "usage: $0 tag|base|sif OUT" >&2
  exit 2
  ;;
esac
