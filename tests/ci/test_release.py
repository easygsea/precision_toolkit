"""Exercise the release workflow offline."""

import fcntl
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
    draft = JOBS["draft"]
    assert set(draft["needs"]) == {"verify", "image"}
    assert draft["permissions"] == {"contents": "write"}
    step = draft["steps"][-1]
    assert step["env"]["SIF_SHA256"] == VERIFY["steps"][-1]["env"]["SIF_SHA256"]
    (tmp_path / "draft").write_text(step["run"])
    (tmp_path / "repo").symlink_to(ROOT)
    checkout, check, bump = JOBS["lint-and-python-tests"]["steps"][:3]
    assert check["if"] == "github.ref_type == 'tag'"
    (tmp_path / ".github").symlink_to(ROOT / ".github")
    (tmp_path / "version").write_text(check["run"])
    assert checkout["with"]["fetch-depth"] == 2
    assert bump["if"] == "github.event_name == 'pull_request'"
    assert bump["env"]["BASE_SHA"] == "${{ github.event.pull_request.base.sha }}"
    assert bump["shell"] == "python"
    (tmp_path / "bump.py").write_text(bump["run"])
    (tmp_path / "hash").write_text(JOBS["image"]["steps"][-2]["run"])
    (tmp_path / "download").write_text(PUBLISH["steps"][-2]["run"])
    (tmp_path / "push").write_text(PUBLISH["steps"][-1]["run"])
    (tmp_path / "verify").write_text(VERIFY["steps"][-1]["run"])
    subprocess.run(["bash", "-eu", "-c", RELEASE], cwd=tmp_path, check=True)
    with (tmp_path / "precision_toolkit/.lock").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cmd = "DEPLOYMENT_ROOT=$PWD python repo/deployment/deploy.py activate 1.9.0"
        assert subprocess.call(["bash", "-c", cmd], cwd=tmp_path) != 0


RELEASE = r"""
export REAL_UV=$(command -v uv) GIT=$(command -v git)
export PATH="$PWD:$PATH" RUNNER_TEMP="$PWD" GITHUB_REF_NAME=v2.3.4
export GITHUB_STEP_SUMMARY=summary GITHUB_OUTPUT=output
export APPTAINER_DOCKER_USERNAME=owner APPTAINER_DOCKER_PASSWORD=secret
reject() { if bash -e "$1"; then echo "Unexpected success: $1"; exit 1; fi; }
git init -q
project_version() { printf '[project]\nversion = "%s"\n' "$1" > pyproject.toml; }
project_version 1.9.9
printf '### v1.9.9\n- Improvement: Old change.\n' > CHANGELOG.md
git add pyproject.toml CHANGELOG.md
export BASE_SHA=$(git write-tree)
project_version 1.9.10
for entry in '' '- Improvement: Old change.' '- Bugfix: OLD  change.'; do
  printf '### v1.9.10\n%s\n### v1.9.9\n- Bugfix: Edit.\n' "$entry" > CHANGELOG.md
  if python bump.py 2>error; then exit 1; fi
  grep -F 'Add a new CHANGELOG.md entry' error
done
printf '### v1.9.10\n- Improvement: New change.\n' > CHANGELOG.md
for v in 1.9.10 1.10.0 2.0.0; do project_version "$v"; python bump.py; done
for v in 1.9.9 1.8.99 1.10 1.10.01; do
  project_version "$v"
  if python bump.py 2>error; then exit 1; fi
  grep -F "$v" error
done
project_version 2.3.4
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
if [[ $2 == --disable-cache ]]; then printf abc > "$3"; exit; fi
if [[ $2 == again ]]; then exit 0; fi
if [[ $1 == push ]]; then echo "$@" >> pushed; exit; fi
test "$3" = oras://ghcr.io/easygsea/precision_toolkit:v2.3.4
test -z "${APPTAINER_DOCKER_PASSWORD:-}$(ls -A "$APPTAINER_CACHEDIR")"
cp payload "$2"
EOF
stub uv <<'EOF'
set -eu
if [[ $1 == venv ]]; then exec "$REAL_UV" "$@"; fi
if [[ $1 == sync ]]; then
  [[ $2 == --locked && ${FAIL:-} != sync ]] || exit 1
  "$REAL_UV" "$@"
  "$REAL_UV" pip install --python .venv/bin/python --no-deps --link-mode=copy \
    "$DEPLOYMENT_ROOT"/*.whl
  tool=.venv/bin/future-tool
  sed 's/convertInversions/future/' .venv/bin/convert-inversions > "$tool"
  chmod +x "$tool"
  packages=(.venv/lib/python*/site-packages)
  module=${packages[0]}/third_party/future.py
  case ${FAIL:-} in
    launcher) chmod -x "$tool";;
    missing) unlink "$tool";;
    module) exit 0;;
    noncallable) echo 'main = None' > "$module"; exit 0;;
  esac
  echo 'def main(): raise RuntimeError("Do not run during deployment")' > "$module"
  exit
fi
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

"$REAL_UV" build --wheel --offline --out-dir "$PWD" repo
export GIT_DIR=$(git -C repo rev-parse --absolute-git-dir)
export GITHUB_SHA=$(git rev-parse HEAD)
export DEPLOYMENT_ROOT=$PWD GITHUB_REPOSITORY=org/pkg UV_OFFLINE=1
export GITHUB_SERVER_URL=https://github.com
stub gh <<'EOF'
set -eu
test "$1 $2 $3 $4 $5" = "release create $GITHUB_REF_NAME --verify-tag --draft"
test "$6 $7 $8" = "--title $GITHUB_REF_NAME --notes-file"
mkdir "$GITHUB_REF_NAME"
cp "$9" "${10}" "${11}" "$GITHUB_REF_NAME/"
EOF
cat > CHANGELOG.md <<'EOF'
### v1.10.0 - 2026-12-14
- Improvement: Keep `Markdown` intact.
- Bugfix: Fix paths.

---

### v1.9.0 - 2026-11-26
- Feature: First example.
EOF
reject draft
GITHUB_REF_NAME=v1.9.0 reject draft
echo '### v1.8.0 - 2026-11-12' >> CHANGELOG.md
GITHUB_REF_NAME=v1.10.0 GITHUB_SHA=bad reject draft
GITHUB_REF_NAME=v1.10.0 SIF_SHA256='' reject draft
# Include a tiny locked project in each real git archive.
stub git <<'EOF'
[[ $1 == archive ]] || exec "$GIT" "$@"
exec "$GIT" "$@" --add-file={main.nf,nextflow.config,pyproject.toml,uv.lock} README.md
EOF
touch main.nf
for v in 1.9.0 1.10.0; do
  printf 'container = "oras://ghcr.io/org/pkg:v%s"' "$v" > nextflow.config
  printf '[project]\nname="fixture"\nversion="%s"\n' "$v" > pyproject.toml
  cat >> pyproject.toml <<'EOF'
[project.scripts]
convert-inversions = "third_party.convertInversions:main"
future-tool = "third_party.future:main"
EOF
  "$REAL_UV" lock
  GITHUB_REF_NAME=v$v bash -e draft
  sha=$(sha256sum "v$v/precision_toolkit.tar.gz")
  jq -e --arg v "$v" --arg sha "${sha%% *}" '
    .version==$v and .commit==env.GITHUB_SHA and
    .source_sha256==$sha and .sif_sha256==env.SIF_SHA256' "v$v/release-manifest.json"
done
diff -u - v1.10.0/release-notes.md <<'EOF'
### v1.10.0 - 2026-12-14

[Full changelog (v1.9.0 → v1.10.0)](https://github.com/org/pkg/compare/v1.9.0...v1.10.0)
[Release notes](https://github.com/org/pkg/blob/main/CHANGELOG.md#v1100---2026-12-14)
- Improvement: Keep `Markdown` intact.
- Bugfix: Fix paths.
EOF
unset GIT_DIR
base=precision_toolkit
latest=$PWD/$base/1.10.0
deploy() { python repo/deployment/deploy.py "$@"; }
fails() { if deploy "$@"; then echo "Unexpected success: $*"; exit 1; fi; }

stub curl <<'EOF'
[[ $6 == --url ]] && shift || exit 1
api=https://api.github.com/repos/easygsea/precision_toolkit
case "$6" in
  "$api"/contents/deployment/deploy.py\?ref=v1.5.[23])
    test "$PWD" = "$DEPLOYMENT_ROOT/agent" || exit 1
    file=../repo/deployment/deploy.py
    jq -n --arg sha "$(git hash-object "$file")" --rawfile src "$file" \
      '{sha:$sha, content:($src | @base64)}' > "$8";;
  */releases\?*) jq -n '
    def release($v): {tag_name:("v"+$v), published_at:"today", draft:false,
      prerelease:false, assets:["precision_toolkit.tar.gz","release-manifest.json"] |
      map({name:., state:"uploaded", browser_download_url:("v"+$v+"/"+.)})};
    [release("1.9.0"),release("1.10.0"),release("2.0.0")+{draft:true},
     release("3.0.0")+{prerelease:true},release("4.0.0")+{assets:[]}]';;
  */commits/*) jq -n '{sha:env.GITHUB_SHA}';;
  */release-manifest.json) jq "${CHANGE:-.}" "$6";;
  *)
    if [[ $FAIL == sighup ]]; then
      printf partial > "$8" || exit 1
      echo "$$" > download.pid
      sleep 30 &
      echo "$!" > worker.pid
      kill -HUP "$PPID"
      exec sleep 30
    fi
    cp "$6" "$8" && test "$FAIL" != download;;
esac
EOF
deploy install 1.9.0
mkdir "$base/main" && fails activate 1.9.0 && rmdir "$base/main"
activate() { deploy activate "$1"; test "$(readlink "$base/main")" = "$1"; }
activate 1.9.0
for v in 2.0.0 3.0.0 4.0.0; do fails install "$v"; done
for error in download sync launcher missing module noncallable; do
  FAIL=$error fails install
  test ! -e "$latest"
done
for field in source_sha256 sif_sha256 version commit; do
  CHANGE=".$field |= gsub(\"[a-f0-9]\";\"0\")" fails install
done
CHANGE='.sif_sha256 = ("0"*64)' fails install 1.9.0
status=0
FAIL=sighup deploy install || status=$?
test "$status" = 129
child=$(cat download.pid)
if kill -0 "$child" 2>/dev/null; then kill -KILL "$child"; exit 1; fi
worker=$(cat worker.pid)
if ps -o stat= -p "$worker" | grep -q '^[^Z]'; then kill -KILL "$worker"; exit 1; fi
sed 's/stage\.rename(target)/&; signal.raise_signal(signal.SIGTERM)/' \
  repo/deployment/deploy.py > interrupted.py
python interrupted.py install || status=$?
test "$status" = 143
test -z "$(find "$base" -maxdepth 1 \( -name '.stage-*' -o -name 1.10.0 \))"
test "$(readlink "$base/main")" = 1.9.0
sed 's/CHECK_SCRIPTS, json.*/&; os.kill(os.getpid(), signal.SIGKILL)/' \
  repo/deployment/deploy.py > killed.py
python killed.py install || status=$?
test "$status" = 137
fails install
fails activate 1.10.0
rm -rf "$latest" "$base"/.stage-*
for task in download install; do
  sed -e "s|\${bamboo.DEPLOYMENT_ROOT}|$PWD|g" \
      -e "s|\${bamboo.PYTHON_EXECUTABLE}|$(command -v python)|g" \
      -e 's/${bamboo.SCRIPT_VERSION}/1.5.2/g' -e 's/${bamboo.buildNumber}/42/g' \
      "repo/deployment/bamboo/$task.sh" > "$task"
done
mkdir agent
(cd agent && bash ../download)
script="$base/deploy/1.5.2/deploy.py"
mkdir -p "$base/deploy/1.5.2"
echo previous > "$script"
jq '.sha = ("0"*40)' agent/deploy-42.json > deploy-42.json
reject install
grep -Fx previous "$script"
test ! -e "$latest"
cp agent/deploy-42.json .
bash install
cmp "$script" repo/deployment/deploy.py
"$latest/.venv/bin/convert-inversions" /dev/null /dev/null /dev/null
test ! -e deploy-42.json
test "$(readlink "$base/main")" = 1.9.0
ln "$script" cached
cp agent/deploy-42.json .
bash install | grep 'Already installed'
test "$script" -ef cached
chmod u+w "$script"
head -c 80 repo/deployment/deploy.py > "$script"
cp agent/deploy-42.json .
bash install
cmp "$script" repo/deployment/deploy.py
for task in download install; do sed 's/1\.5\.2/1.5.3/g' "$task" > "$task-new"; done
(cd agent && bash ../download-new)
cp agent/deploy-42.json .
bash install-new
cmp "$script" "$base/deploy/1.5.3/deploy.py"
grep -F "$latest/precision_toolkit.sif" "$latest/nextflow.config"
test -z "$(find "$latest" ! -type l -perm -200)"
for cmd in curl uv apptainer; do echo 'exit 1' | stub "$cmd"; done
activate 1.10.0
python "$script" activate 1.9.0
test "$(readlink "$base/main")" = 1.9.0
for v in "" ../ 3.0.0; do fails activate $v; done
chmod u+w "$latest/$base.sif" && echo corrupt > "$latest/$base.sif"
fails activate 1.10.0
test "$(readlink "$base/main")" = 1.9.0
"""
