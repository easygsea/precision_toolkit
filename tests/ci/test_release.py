"""Exercise the release workflow offline."""

import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/check.yml").read_text())
JOBS = WORKFLOW["jobs"]
PUBLISH = JOBS["publish"]
VERIFY = JOBS["verify"]


def test_release(tmp_path: Path) -> None:
    """Check the publication gate and run the release commands offline."""
    assert WORKFLOW[True]["push"]["tags"] == ["v[0-9]+.[0-9]+.[0-9]+"]
    assert WORKFLOW["concurrency"]["group"].endswith("|| github.ref }}")
    assert WORKFLOW["permissions"] == {"contents": "read"}
    writers = [j for j in JOBS.values() if "packages" in j.get("permissions", {})]
    assert writers == [PUBLISH] and PUBLISH["permissions"]["packages"] == "write"
    required = {"lint-and-python-tests", "image", "suite", "workflow-tests"}
    assert set(PUBLISH["needs"]) == required
    assert PUBLISH["if"] == (
        "success() && github.event_name == 'push' && "
        "github.ref_type == 'tag' && !github.event.deleted"
    )
    assert PUBLISH["steps"][-3:-1] == JOBS["suite"]["steps"][3:5]
    assert "artifact-ids" in PUBLISH["steps"][-3]["with"]
    assert set(VERIFY["needs"]) == {"publish", "image"}
    assert VERIFY["steps"][-1]["env"] == PUBLISH["steps"][-2]["env"]
    check = JOBS["lint-and-python-tests"]["steps"][1]
    assert check["if"] == "github.ref_type == 'tag'"
    (tmp_path / ".github").symlink_to(ROOT / ".github")
    (tmp_path / "version").write_text(check["run"])
    (tmp_path / "hash").write_text(JOBS["image"]["steps"][-2]["run"])
    (tmp_path / "download").write_text(PUBLISH["steps"][-2]["run"])
    (tmp_path / "push").write_text(PUBLISH["steps"][-1]["run"])
    (tmp_path / "verify").write_text(VERIFY["steps"][-1]["run"])
    subprocess.run(["bash", "-eu", "-c", RELEASE], cwd=tmp_path, check=True)


RELEASE = r"""
export PATH="$PWD:$PATH" RUNNER_TEMP="$PWD" GITHUB_REF_NAME=v2.3.4
export GITHUB_STEP_SUMMARY=summary GITHUB_OUTPUT=output
export APPTAINER_DOCKER_USERNAME=owner APPTAINER_DOCKER_PASSWORD=secret
reject() { if bash -e "$1"; then echo "Unexpected success: $1"; exit 1; fi; }
printf '[project]\nversion = "2.3.4"\n' > pyproject.toml
for tag in v2.3.5 v2.3.4rc1 2.3.4; do GITHUB_REF_NAME=$tag reject version; done
bash -e version
export SIF_SHA256=ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad
printf abc > precision_toolkit.sif
bash -e hash
grep -Fx "sha256=$SIF_SHA256" output
bash -e download
mv precision_toolkit.sif payload
reject download
printf xyz > precision_toolkit.sif
reject download
cp payload precision_toolkit.sif

stub() { { echo '#!/bin/bash'; cat; } > "$1"; chmod +x "$1"; }
stub curl <<'EOF'
[[ $* == *ghcr.io/token* ]] && { echo '{"token":"token"}'; exit; }
[[ $* == *"Bearer token"*"/manifests/v2.3.4" ]] || exit 1
echo '{"errors":[{"code":"MANIFEST_UNKNOWN"}]}' > manifest
if [[ -f pushed ]]; then echo 200
elif [[ $STATUS == invalid ]]; then echo bad > manifest; echo 404
else echo "$STATUS"; fi
EOF
stub apptainer <<'EOF'
set -eu
if [[ $2 == again ]]; then exit 0; fi
if [[ $1 == push ]]; then echo "$@" >> pushed; exit; fi
test "$3" = oras://ghcr.io/easygsea/precision_toolkit:v2.3.4
test -z "${APPTAINER_DOCKER_PASSWORD:-}$(ls -A "$APPTAINER_CACHEDIR")"
cp payload "$2"
EOF
stub uv <<'EOF'
set -eu
[[ $* == *test_signal_correlation.yaml::signal_correlation_vaf* ]]
image=$NXF_APPTAINER_CACHEDIR/ghcr.io-easygsea-precision_toolkit-v2.3.4.img
if [[ -f $image ]]; then
  echo warm >> calls
  if [[ $MODE == retry ]]; then apptainer pull again; fi
else
  echo cold >> calls
  cp payload "$image"
  if [[ $MODE == wrong ]]; then echo changed >> "$image"; fi
fi
EOF

for status in 403 500 200 invalid; do STATUS=$status reject push; done
export STATUS=404
bash -e push
reject push
test "$(cat pushed)" = "push precision_toolkit.sif oras://ghcr.io/easygsea/precision_toolkit:v2.3.4"
MODE=ok bash -e verify
test "$(cat calls)" = $'cold\nwarm'
grep -F "Nextflow warm cache SHA-256: $SIF_SHA256" summary
MODE=wrong reject verify
MODE=retry reject verify
printf xyz > payload
MODE=ok reject verify
"""
