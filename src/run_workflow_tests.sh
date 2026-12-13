#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sif=${1:?usage: $0 PATH_TO_SIF [pytest args...]; build one with src/test_image.sh}
shift
die() {
  echo "$1" >&2
  exit 1
}
[[ -f "$sif" ]] || die "SIF image $sif not found."
export PT_TEST_SIF
PT_TEST_SIF=$(realpath "$sif")
nextflow=$(command -v nextflow) || die "nextflow is required."
shim=$(mktemp -d)
trap 'rm -rf "$shim"' EXIT
cat >"$shim/override.config" <<EOF_CONFIG
process {
    container = 'file://' + System.getenv('PT_TEST_SIF')
    cpus = 1
    memory = '2 GB'
    withLabel: dynamic_resource {
        cpus = 1
        memory = '2 GB'
    }
}
EOF_CONFIG
printf '#!/usr/bin/env bash\nexec %q -c %q "$@"\n' "$nextflow" "$shim/override.config" >"$shim/nextflow"
chmod +x "$shim/nextflow"
threads=$(nproc)
PATH="$shim:$PATH" uv run --locked pytest "${PT_WORKFLOW_TESTS:-tests/workflow}" \
  --workflow-threads "$((threads > 8 ? 8 : threads))" --ga --symlink --no-cov --durations=0 "$@"
