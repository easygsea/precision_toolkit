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
        assert result.stdout.strip() == str(out / "toolkit.sif")
        assert (out / "toolkit.sif").read_text().strip() == str(out / "base")
        if mode == "local":
            assert out.stat().st_mode & 0o777 == 0o700
