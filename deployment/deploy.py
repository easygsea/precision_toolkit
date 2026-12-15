"""Install published releases and explicitly switch production on Linux."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

PAGE_SIZE = 100
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
MANIFEST = "release-manifest.json"
SOURCE = "precision_toolkit.tar.gz"
SIF = "precision_toolkit.sif"
RECEIPT = ".installed-sha256"


def fetch(url: str, output: Path | None = None) -> dict | list:
    """Read public GitHub metadata or stream a release asset to disk."""
    cmd = ["curl", "-fsSL", "--proto", "=https", "--retry", "3", url]
    if output:
        subprocess.run([*cmd, "-o", output], check=True)
        return {}
    return json.loads(subprocess.check_output(cmd))


def select_release(api: str, requested: str | None) -> tuple[dict, str]:
    """Choose by numeric version across pages, ignoring releases without assets."""
    candidates = {}
    page = 1
    while True:
        releases = fetch(f"{api}/releases?per_page={PAGE_SIZE}&page={page}")
        if not isinstance(releases, list):
            raise TypeError("Expected a GitHub release list")
        for release in releases:
            tag = release["tag_name"]
            version = tag.removeprefix("v")
            if (
                release["draft"]
                or release["prerelease"]
                or not release["published_at"]
                or tag != f"v{version}"
                or not VERSION.fullmatch(version)
                or (requested and requested != version)
            ):
                continue
            assets = {
                a["name"]: a["browser_download_url"]
                for a in release["assets"]
                if a["state"] == "uploaded"
            }
            if {SOURCE, MANIFEST} <= assets.keys():
                candidates[tuple(map(int, version.split(".")))] = (version, assets)
        if len(releases) < PAGE_SIZE or (requested and candidates):
            break
        page += 1
    if not candidates:
        raise ValueError(f"No eligible published release for {requested or 'latest'}")
    version, assets = candidates[max(candidates)]
    manifest = validate_manifest(fetch(assets[MANIFEST]), version)
    commit = fetch(f"{api}/commits/v{version}")
    if not isinstance(commit, dict) or commit["sha"] != manifest["commit"]:
        raise ValueError("Tag and manifest commits differ")
    return manifest, assets[SOURCE]


def validate_manifest(data: object, version: str) -> dict:
    """Require both digests and an exact version and commit."""
    if (
        not isinstance(data, dict)
        or data["version"] != version
        or not re.fullmatch("[a-f0-9]{40}", data["commit"])
        or not all(
            re.fullmatch("[a-f0-9]{64}", data[key])
            for key in ("source_sha256", "sif_sha256")
        )
    ):
        raise ValueError("Invalid release manifest")
    return data


def digest(path: Path) -> str:
    """Stream a file without loading the image into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(root: Path) -> str:
    """Bind activation to the sealed tree, including symlinks and file modes."""
    checksum = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path == root / RECEIPT:
            continue
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            value = os.readlink(path)
        elif stat.S_ISREG(mode):
            value = digest(path)
        elif stat.S_ISDIR(mode):
            value = ""
        else:
            raise ValueError(f"Unexpected file type: {path}")
        checksum.update(json.dumps([str(path.relative_to(root)), mode, value]).encode())
    return checksum.hexdigest()


def verify(root: Path, expected: dict | None = None) -> None:
    """Reject incomplete, modified or conflicting installations."""
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o222:
        raise ValueError(f"Expected a sealed installation at {root}")
    manifest = json.loads((root / MANIFEST).read_text())
    validate_manifest(manifest, root.name)
    if expected is not None and expected != manifest:
        raise ValueError(f"Conflicting manifest at {root}")
    receipt = root / RECEIPT
    if receipt.is_symlink() or receipt.read_text() != fingerprint(root):
        raise ValueError(f"Installation integrity check failed at {root}")


def smoke(root: Path) -> None:
    """Check the interpreter and installed package without writing bytecode."""
    subprocess.run(
        [root / ".venv/bin/python", "-IB", "-c", "import precision_toolkit"],
        cwd=root,
        check=True,
    )


def install(base: Path, temp: Path, version: str | None) -> None:
    """Verify both downloads before extracting or running any release code."""
    repo = os.getenv("GITHUB_REPOSITORY", "easygsea/precision_toolkit")
    manifest, url = select_release(f"https://api.github.com/repos/{repo}", version)
    version = manifest["version"]
    target = base / version
    if target.exists() or target.is_symlink():
        verify(target, manifest)
        print(f"Already installed {target}")
        return

    archive = temp / SOURCE
    image = temp / SIF
    fetch(url, archive)
    if digest(archive) != manifest["source_sha256"]:
        raise ValueError("Source checksum mismatch")
    uri = f"oras://ghcr.io/{repo.lower()}:v{version}"
    subprocess.run(["apptainer", "pull", "--disable-cache", image, uri], check=True)
    if digest(image) != manifest["sif_sha256"]:
        raise ValueError("SIF checksum mismatch")

    stage = temp / "tree"
    stage.mkdir()
    with tarfile.open(archive, "r:gz") as tar:
        if tar.pax_headers.get("comment") != manifest["commit"]:
            raise ValueError("Archive commit mismatch")
        if any(not (item.isdir() or item.isfile()) for item in tar):
            raise ValueError("Only regular files and directories are supported")
        tar.extractall(stage, filter="data")
    project = tomllib.loads((stage / "pyproject.toml").read_text())
    if project["project"]["version"] != version or not (stage / "main.nf").is_file():
        raise ValueError("Invalid source version or missing workflow")
    config = stage / "nextflow.config"
    original = config.read_text()
    if original.count(f'container = "{uri}"') != 1:
        raise ValueError("Expected one matching Nextflow container")
    config.write_text(original.replace(f'"{uri}"', f'"{target / SIF}"'))
    image.rename(stage / SIF)
    (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")

    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(stage / ".venv")}
    subprocess.run(["uv", "venv", "--relocatable"], cwd=stage, env=env, check=True)
    subprocess.run(
        ["uv", "sync", "--locked", "--no-dev", "--no-editable", "--link-mode", "copy"],
        cwd=stage,
        env=env,
        check=True,
    )
    smoke(stage)
    for path in stage.rglob("*"):
        if not path.is_symlink():
            path.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)
    receipt = stage / RECEIPT
    receipt.write_text(fingerprint(stage))
    receipt.chmod(0o444)
    stage.rename(target)
    try:
        target.chmod(0o555)
        smoke(target)
    except BaseException:
        target.chmod(0o755)
        target.rename(stage)
        raise
    print(f"Installed {target}")


def activate(base: Path, temp: Path, version: str) -> None:
    """Switch main atomically under the same lock as installation."""
    main = base / "main"
    if main.exists() and not main.is_symlink():
        raise ValueError(f"Manual migration required for {main}")
    verify(base / version)
    smoke(base / version)
    link = temp / "main"
    link.symlink_to(version)
    link.replace(main)
    print(f"Activated {version}")


def main() -> None:
    """Run a single deployment operation with an exclusive lock."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["install", "activate"])
    parser.add_argument("version", nargs="?")
    args = parser.parse_args()
    if args.version is not None and not VERSION.fullmatch(args.version):
        parser.error("Use a numeric X.Y.Z version")
    if args.operation == "activate" and not args.version:
        parser.error("Activation requires an explicit version")
    root = Path(os.environ["DEPLOYMENT_ROOT"])
    base = root.resolve() / "precision_toolkit"
    if not root.is_absolute() or not re.fullmatch(r"[\w./-]+", str(base)):
        parser.error("Use an absolute deployment path without special characters")
    base.mkdir(parents=True, exist_ok=True)
    with (base / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=base, prefix=".stage-") as temp:
            action = install if args.operation == "install" else activate
            action(base, Path(temp), args.version)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        tarfile.TarError,
        subprocess.CalledProcessError,
    ) as error:
        sys.exit(f"Deployment failed: {error}")
