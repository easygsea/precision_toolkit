"""Exercise test_image.sh without Docker or privileges."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "src/test_image.sh"
STUB_BUILD = """
git() { if [[ $1 == archive ]]; then tar -cf - README.md; fi; }
bash() { test -d "$3" && echo "$3" > "$2"; }
sudo() { :; }
source "$0"
"""


@pytest.mark.parametrize("mode", ["local", "runner", "symlink"])
def test_image_cache(tmp_path: Path, mode: str) -> None:
    """Check cache reuse, local permissions, runner output and symlink rejection."""
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    out = tmp_path / ".cache/precision_toolkit_image"
    if mode == "runner":
        out = tmp_path / "runner"
        env["RUNNER_TEMP"] = str(out)
    if mode == "symlink":
        out.parent.mkdir()
        out.symlink_to(tmp_path)
    cmd = ["/bin/bash", "-c", STUB_BUILD, str(SCRIPT)]
    for _ in range(2):
        result = subprocess.run(
            cmd, env=env, capture_output=True, text=True, check=False
        )
        if mode == "symlink":
            assert result.returncode == 1
            assert "Refusing untrusted image cache" in result.stderr
            return
        result.check_returncode()
        assert result.stdout.strip() == str(out / "precision_toolkit.sif")
        assert (out / "precision_toolkit.sif").read_text().strip() == str(out / "base")
        if mode == "local":
            assert out.stat().st_mode & 0o777 == 0o700


def test_restored_base_skips_docker(tmp_path: Path) -> None:
    """A fresh runner with a restored base only builds the final SIF."""
    builder = (
        SCRIPT.parents[1]
        / "deployment/bamboo/01-build-setup/05.build_apptainer_image.sh"
    )
    for name in ("Dockerfile", "pyproject.toml", "uv.lock", "cached_base.sif"):
        (tmp_path / name).touch()
    stubs = """
    sha256sum() { cat >/dev/null; echo cached; }
    docker() { echo docker >> calls; return 1; }
    sed() { echo "$*" >> calls; }
    sudo() { echo "$*" >> calls; }
    source "$0" toolkit.sif .
    """
    subprocess.run(["/bin/bash", "-c", stubs, str(builder)], cwd=tmp_path, check=True)
    assert (tmp_path / "calls").read_text().splitlines() == [
        "-i s|^From:.*|From: ./cached_base.sif| apptainer.def",
        "apptainer build toolkit.sif apptainer.def",
    ]
