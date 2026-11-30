#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

SIF="${1:?usage: $0 PATH_TO_SIF [pytest args...]}"
shift
[[ -f "${SIF}" ]] || {
  echo "SIF image ${SIF} not found; build it with src/test_image.sh sif PATH." >&2
  exit 1
}
SIF="$(cd "$(dirname "${SIF}")" && pwd)/$(basename "${SIF}")"

REAL_NEXTFLOW="$(command -v nextflow)" || {
  echo "nextflow is required." >&2
  exit 1
}

SHIM="$(mktemp -d)"
trap 'rm -rf "${SHIM}"' EXIT

cat >"${SHIM}/override.config" <<EOF
process.container = 'file://${SIF}'
process {
    cpus = 1
    memory = '2 GB'
    withLabel: dynamic_resource {
        cpus = 1
        memory = '2 GB'
    }
}
EOF

cat >"${SHIM}/nextflow" <<EOF
#!/usr/bin/env bash
exec "${REAL_NEXTFLOW}" -c "${SHIM}/override.config" "\$@"
EOF
chmod +x "${SHIM}/nextflow"
export PATH="${SHIM}:${PATH}"

THREADS=$(nproc)
((THREADS > 8)) && THREADS=8
((THREADS < 1)) && THREADS=1

uv run --locked pytest tests/workflow --workflow-threads "${THREADS}" --ga --symlink --no-cov --durations=0 "$@"
