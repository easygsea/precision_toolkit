"""Test the public deployment CLI with offline GitHub, GHCR and uv fixtures."""

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deployment/deploy.py"
COMMIT = "a" * 40
SIF = "precision_toolkit.sif"
MANIFEST = "release-manifest.json"
ARCHIVE = "precision_toolkit.tar.gz"


def release(root: Path, version: str, **flags: bool) -> dict:
    """Make a source archive, image and independently calculated manifest."""
    folder = root / f"v{version}"
    folder.mkdir()
    (folder / "main.nf").touch()
    (folder / "nextflow.config").write_text(
        f'container = "oras://ghcr.io/example/toolkit:v{version}"'
    )
    (folder / "pyproject.toml").write_text(
        f'[project]\nname="fixture"\nversion="{version}"\nrequires-python=">=3.11"\n'
    )
    subprocess.run(["uv", "lock", "--offline"], cwd=folder, check=True)
    with tarfile.open(folder / ARCHIVE, "w:gz", pax_headers={"comment": COMMIT}) as tar:
        for name in ("main.nf", "nextflow.config", "pyproject.toml", "uv.lock"):
            tar.add(folder / name, arcname=name)
    (folder / SIF).write_text(version)
    manifest = {
        "version": version,
        "commit": COMMIT,
        "source_sha256": hashlib.sha256((folder / ARCHIVE).read_bytes()).hexdigest(),
        "sif_sha256": hashlib.sha256((folder / SIF).read_bytes()).hexdigest(),
    }
    (folder / MANIFEST).write_text(json.dumps(manifest))
    assets = [
        {"name": n, "state": "uploaded", "browser_download_url": str(folder / n)}
        for n in (ARCHIVE, MANIFEST)
    ]
    return {
        "tag_name": f"v{version}",
        "draft": False,
        "prerelease": False,
        "published_at": "2026-01-01",
        "assets": assets,
    } | flags


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide fake commands and a real relocatable offline uv environment."""
    releases = [
        release(tmp_path, "1.9.0"),
        release(tmp_path, "1.10.0"),
        release(tmp_path, "2.0.0", draft=True),
        release(tmp_path, "3.0.0", prerelease=True),
    ]
    releases.append(releases[0] | {"tag_name": "v4.0.0", "assets": []})
    (tmp_path / "releases").write_text(json.dumps(releases))
    commands = {
        "curl": r"""
case "$6" in
  */releases\?*) cat "$HOST/releases";;
  */commits/*) echo '{"sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}';;
  */release-manifest.json) cat "$6";;
  *) cp "$6" "$8"; test "$FAIL" != download;;
esac
""",
        "apptainer": """
test "$1 $2" = 'pull --disable-cache'
cp "$HOST/${4##*:}/precision_toolkit.sif" "$3"
""",
        "uv": """
"$REAL_UV" "$@"
if [[ $1 == sync ]]; then
    test "$FAIL" != sync
    [[ $2 == --locked ]]
    site=$(.venv/bin/python -c 'import site;print(site.getsitepackages()[0])')
    touch "$site/precision_toolkit.py"
fi
""",
    }
    for name, script in commands.items():
        path = tmp_path / name
        path.write_text("#!/bin/bash\nset -e\n" + script)
        path.chmod(0o755)
    monkeypatch.setenv("REAL_UV", str(shutil.which("uv")))
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("HOST", str(tmp_path))
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("DEPLOYMENT_ROOT", str(tmp_path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/toolkit")
    return tmp_path / "precision_toolkit"


def run(*args: str, fails: bool = False) -> str:
    """Check exit status and return diagnostic output."""
    result = subprocess.run(
        [sys.executable, SCRIPT, *args], capture_output=True, text=True, check=False
    )
    assert bool(result.returncode) == fails, result.stderr
    return result.stderr if fails else result.stdout


def test_lifecycle(host: Path) -> None:
    """Exercise selection, repeat installation, manual switch and offline rollback."""
    run("install")
    current = host / "1.10.0"
    main = host / "main"
    assert not main.is_symlink()
    assert str(current / SIF) in (current / "nextflow.config").read_text()
    assert all(
        not p.stat().st_mode & 0o222 for p in current.rglob("*") if not p.is_symlink()
    )
    assert "Already installed" in run("install")
    run("install", "1.9.0")
    main.mkdir()
    assert "migration" in run("activate", "1.9.0", fails=True)
    main.rmdir()
    for command in ("curl", "uv", "apptainer"):
        (host.parent / command).write_text("#!/bin/bash\nexit 1\n")
    for version in ("1.9.0", "1.10.0", "1.9.0"):
        run("activate", version)
        assert main.readlink() == Path(version)
    for args in [(), ("../",), ("3.0.0",)]:
        run("activate", *args, fails=True)
    (current / SIF).chmod(0o644)
    (current / SIF).write_text("corrupt")
    run("activate", "1.10.0", fails=True)
    assert main.readlink() == Path("1.9.0")


def test_failures(host: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail closed while retaining production and cleaning staging."""
    run("install", "1.9.0")
    run("activate", "1.9.0")
    for version in ("2.0.0", "3.0.0", "4.0.0"):
        run("install", version, fails=True)
    with (host / ".lock").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run("install", fails=True)
    for failure in ("download", "sync", ""):
        monkeypatch.setenv("FAIL", failure)
        if failure:
            run("install", fails=True)
    for name in (SIF, ARCHIVE):
        path = host.parent / "v1.10.0" / name
        original = path.read_bytes()
        path.write_bytes(b"wrong")
        assert "checksum" in run("install", fails=True)
        path.write_bytes(original)
    path = host.parent / "v1.10.0" / MANIFEST
    manifest = json.loads(path.read_text())
    for change in ({"version": "1.9.0"}, {"commit": "b" * 40}):
        path.write_text(json.dumps(manifest | change))
        run("install", fails=True)
    path = host.parent / "v1.9.0" / MANIFEST
    path.write_text(json.dumps(json.loads(path.read_text()) | {"sif_sha256": "0" * 64}))
    assert "Conflicting" in run("install", "1.9.0", fails=True)
    assert (host / "main").readlink() == Path("1.9.0")
    assert not (host / "1.10.0").exists()
    assert not list(host.glob(".stage-*"))
