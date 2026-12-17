"""Install verified releases or switch production to a local version."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import sys
import tarfile
import tomllib
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from subprocess import PIPE, CalledProcessError, Popen  # nosec B404
from tempfile import TemporaryDirectory

VERSION = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
REPO = os.getenv("GITHUB_REPOSITORY", "easygsea/precision_toolkit")
API = f"https://api.github.com/repos/{REPO}"
CURL = ["curl", "-fsSL", "--proto", "=https", "--retry", "3", "--url"]
SOURCE, SIF = "precision_toolkit.tar.gz", "precision_toolkit.sif"
MANIFEST, RECEIPT = "release-manifest.json", ".installed-sha256"
PAGE_SIZE = 100
SYNC = ["uv", "sync", "--locked", "--no-dev", "--no-editable", "--link-mode=copy"]
PYTHON = [".venv/bin/python", "-IB", "-c"]
SMOKE = [*PYTHON, "import precision_toolkit"]
CHECK_SCRIPTS = """
import json, os, sys
from importlib.metadata import EntryPoint
from pathlib import Path
import precision_toolkit

for name, target in json.loads(sys.argv[1]).items():
    launcher = Path(sys.executable).with_name(name)
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        sys.exit(f"Missing or non-executable launcher: {launcher}")
    if not callable(EntryPoint(name, target, "console_scripts").load()):
        sys.exit(f"Non-callable entry point: {name} -> {target}")
"""
ERRORS = (OSError, ValueError, LookupError, TypeError, tarfile.TarError)


def terminate(signum: int, _frame: object) -> None:
    """Interrupt the active command before staging cleanup."""
    signal.signal(signum, signal.SIG_IGN)
    sys.exit(128 + signum)


def require(ok: object, message: str) -> None:
    """Stop on a failed deployment invariant."""
    if not ok:
        sys.exit(message)


def check_call(cmd: Sequence[str | Path], cwd: Path | None = None) -> bytes:
    """Run approved commands without a shell and capture curl responses."""
    tool, *args = cmd
    path = shutil.which(str(tool)) if tool in {"curl", "apptainer", "uv"} else None
    if cwd and tool == PYTHON[0]:
        path = str(cwd / tool)
    if not path or not os.path.isabs(path):
        sys.exit(f"Unsupported command or missing absolute path: {tool}")
    out = PIPE if tool == "curl" else None
    with Popen([path, *args], cwd=cwd, stdout=out, start_new_session=True) as proc:  # nosec B603
        try:
            stdout, _ = proc.communicate()
        except BaseException:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            raise
        if proc.returncode:
            raise CalledProcessError(proc.returncode, proc.args, output=stdout)
        return stdout or b""


def fetch_json(url: str) -> dict | list:
    """Read GitHub metadata using the same HTTPS options as the archive download."""
    return json.loads(check_call([*CURL, url]))


def release(requested: str | None) -> tuple[dict, str]:
    """Find the highest eligible numeric version across all release pages."""
    candidates = {}
    for page in range(1, sys.maxsize):
        url = f"{API}/releases?per_page={PAGE_SIZE}&page={page}"
        rows = fetch_json(url)
        if not isinstance(rows, list):
            sys.exit("Expected a release list")
        for row in rows:
            if row["draft"] or row["prerelease"] or not row["published_at"]:
                continue
            match = re.fullmatch(f"v({VERSION})", row["tag_name"])
            if not match or (requested and requested != match[1]):
                continue
            uploaded = (a for a in row["assets"] if a["state"] == "uploaded")
            assets = {a["name"]: a["browser_download_url"] for a in uploaded}
            if {SOURCE, MANIFEST} <= assets.keys():
                candidates[match[1]] = assets
        if len(rows) < PAGE_SIZE or (requested and candidates):
            break
    require(candidates, f"No eligible published release for {requested or 'latest'}")
    version = max(candidates, key=lambda v: tuple(map(int, v.split("."))))
    assets = candidates[version]
    data = fetch_json(assets[MANIFEST])
    tag = fetch_json(f"{API}/commits/v{version}")
    if not isinstance(data, dict) or not isinstance(tag, dict):
        sys.exit("Invalid release metadata")
    require(data["version"] == version, "Release version mismatch")
    for key, size in (("commit", 40), ("source_sha256", 64), ("sif_sha256", 64)):
        require(re.fullmatch(f"[a-f0-9]{{{size}}}", data[key]), f"Invalid {key}")
    require(data["commit"] == tag["sha"], "Tag commit mismatch")
    return data, assets[SOURCE]


def digest(path: Path) -> str:
    """Stream the SHA-256 of a regular file."""
    require(path.is_file(), f"Expected file: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(root: Path, *, seal: bool = False) -> str:
    """Cover paths, modes, contents and symlink targets without following links."""
    checksum = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path == root / RECEIPT:
            continue
        if path.is_symlink():
            value = os.readlink(path)
        else:
            if seal:
                path.chmod(0o555 if path.stat().st_mode & 0o111 else 0o444)
            value = "" if path.is_dir() else digest(path)
        entry = [str(path.relative_to(root)), path.lstat().st_mode, value]
        checksum.update(json.dumps(entry).encode())
    return checksum.hexdigest()


def install(target: Path, temp: Path, data: dict, url: str) -> None:
    """Verify downloads and relocated commands before sealing, or roll back."""
    archive, image, stage = temp / SOURCE, temp / SIF, temp / "tree"
    uri = f"oras://ghcr.io/{REPO.lower()}:v{target.name}"
    check_call([*CURL, url, "-o", archive])
    require(digest(archive) == data["source_sha256"], "Source checksum mismatch")
    check_call(["apptainer", "pull", "--disable-cache", image, uri])
    require(digest(image) == data["sif_sha256"], "SIF checksum mismatch")
    with tarfile.open(archive, "r:gz") as tar:
        require(tar.pax_headers.get("comment") == data["commit"], "Wrong commit")
        require(all(m.isfile() or m.isdir() for m in tar), "Unsafe archive entry")
        tar.extractall(stage, filter="data")
    project = tomllib.loads((stage / "pyproject.toml").read_text())["project"]
    require(project["version"] == target.name, "Source version mismatch")
    require((stage / "main.nf").is_file(), "Missing workflow")
    config = stage / "nextflow.config"
    text = config.read_text()
    require(text.count(f'container = "{uri}"') == 1, "Unexpected Nextflow container")
    config.write_text(text.replace(f'"{uri}"', f'"{target / SIF}"'))
    image.rename(stage / SIF)
    (stage / MANIFEST).write_text(json.dumps(data, indent=2) + "\n")
    os.environ["UV_PROJECT_ENVIRONMENT"] = str(stage / ".venv")
    check_call(["uv", "venv", "--relocatable"], cwd=stage)
    check_call(SYNC, cwd=stage)
    check_call(SMOKE, cwd=stage)
    try:
        stage.rename(target)
        check_call([*PYTHON, CHECK_SCRIPTS, json.dumps(project["scripts"])], cwd=target)
        receipt = target / RECEIPT
        receipt.write_text(fingerprint(target, seal=True))
        receipt.chmod(0o444)
        target.chmod(0o555)
    except BaseException:
        if not stage.exists() and target.exists():
            target.chmod(0o755)
            target.rename(stage)
        raise
    print(f"Installed {target}")


def deploy(base: Path, temp: Path, args: argparse.Namespace) -> None:
    """Verify existing versions before a repeat install or offline activation."""
    main = base / "main"
    remote = None
    if args.operation == "install":
        remote, url = release(args.version)
        target = base / remote["version"]
        if not os.path.lexists(target):
            return install(target, temp, remote, url)
    else:
        require(main.is_symlink() or not main.exists(), "Manual migration required")
        target = base / args.version
    require(target.is_dir() and not target.is_symlink(), "Invalid installation")
    require(not target.stat().st_mode & 0o222, "Writable installation")
    local = json.loads((target / MANIFEST).read_text())
    require(local["version"] == target.name, "Wrong version")
    receipt = target / RECEIPT
    require(not receipt.is_symlink(), "Invalid receipt")
    require(receipt.read_text() == fingerprint(target), "Installation modified")
    if remote:
        require(local == remote, "Conflicting manifest")
        return print(f"Already installed {target}")
    check_call(SMOKE, cwd=target)
    link = temp / "main"
    link.symlink_to(target.name)
    link.replace(main)
    print(f"Activated {target.name}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGHUP, terminate)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["install", "activate"])
    parser.add_argument("version", nargs="?")
    args = parser.parse_args()
    if args.version is not None or args.operation == "activate":
        require(re.fullmatch(VERSION, args.version or ""), "Expected X.Y.Z")
    try:
        root = Path(os.environ["DEPLOYMENT_ROOT"])
        base = root.resolve() / "precision_toolkit"
        require(root.is_absolute() and re.fullmatch(r"[\w./-]+", str(base)), "Bad root")
        base.mkdir(parents=True, exist_ok=True)
        with (base / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with TemporaryDirectory(dir=base, prefix=".stage-") as tmp:
                deploy(base, Path(tmp), args)
    except ERRORS + (CalledProcessError,) as error:
        sys.exit(f"Deployment failed: {error}")
