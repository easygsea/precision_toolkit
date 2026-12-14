#!/usr/bin/env bash
set -euo pipefail
root=$(mktemp -d "$RUNNER_TEMP/verification.XXXXXXXX")
export NXF_APPTAINER_CACHEDIR="$root/images" APPTAINER_CACHEDIR="$root/runtime"
mkdir "$root"/{home,pull,images,runtime,bin}
verify() {
  echo "$SIF_SHA256  $2" | sha256sum -c -
  echo "$1 SHA-256: $SIF_SHA256" >>"$GITHUB_STEP_SUMMARY"
}
env -i PATH="$PATH" HOME="$root/home" APPTAINER_CACHEDIR="$root/pull" \
  apptainer pull "$root/precision_toolkit.sif" "oras://ghcr.io/easygsea/precision_toolkit:$GITHUB_REF_NAME"
verify "Anonymous pull" "$root/precision_toolkit.sif"

echo "process.resourceLimits = [cpus: 1, memory: '2 GB']" >"$root/limits.config"
printf '#!/bin/bash\nexec %q -c %q "$@"\n' "$(command -v nextflow)" "$root/limits.config" >"$root/bin/nextflow"
chmod +x "$root/bin/nextflow"
export PATH="$root/bin:$PATH"
workflow() {
  uv run --locked pytest tests/workflow/test_signal_correlation.yaml::signal_correlation_vaf \
    --basetemp="$root/$1" --workflow-threads 1 --ga --symlink --no-cov
  verify "Nextflow $1 cache" "$NXF_APPTAINER_CACHEDIR/ghcr.io-easygsea-precision_toolkit-$GITHUB_REF_NAME.img"
}
workflow cold
printf "#!/bin/bash\n[[ \$1 != pull ]] || exit 1\nexec %q \"\$@\"\n" "$(command -v apptainer)" >"$root/bin/apptainer"
chmod +x "$root/bin/apptainer"
workflow warm
