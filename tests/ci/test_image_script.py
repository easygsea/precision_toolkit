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


def test_base_cache(tmp_path: Path) -> None:
    """Reuse a saved base across version bumps, invalidate on dependency changes."""
    builder = SCRIPT.parents[1] / ".github/scripts/build_apptainer_image.sh"
    (tmp_path / "Dockerfile").touch()
    stubs = """
    docker() { echo docker >> calls; }
    sed() { if [[ $1 != -i ]]; then command sed "$@"; fi; }
    sudo() { echo "$3" >> calls; touch "$3"; }
    source "$0" toolkit.sif . "$@"
    """

    def build(version: str, dep: str, *args: str) -> list[str]:
        toolkit = f'name = "precision-toolkit"\nversion = "{version}"\n'
        (tmp_path / "pyproject.toml").write_text(f"[project]\n{toolkit}")
        (tmp_path / "uv.lock").write_text(
            f'[[package]]\n{toolkit}[[package]]\nname = "example"\nversion = "{dep}"\n'
        )
        calls = tmp_path / "calls"
        calls.write_text("")
        cmd = ["/bin/bash", "-c", stubs, str(builder), *args]
        subprocess.run(cmd, cwd=tmp_path, check=True)
        return calls.read_text().splitlines()

    assert build("1", "1", "--base-only")[0] == "docker"
    assert not (tmp_path / "toolkit.sif").exists()
    assert build("2", "1") == ["toolkit.sif"]
    assert build("2", "2")[0] == "docker"
