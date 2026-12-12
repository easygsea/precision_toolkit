"""Shared setup for tests that invoke console scripts by name."""

import shutil

import pytest


@pytest.fixture(autouse=True, scope="session")
def console_scripts_on_path() -> None:
    """Stop early when the package console scripts are not on ``PATH``."""
    if shutil.which("compile-dragen-metrics") is None:
        pytest.exit(
            "Console scripts are not on PATH: run these tests with `uv run pytest`.",
            returncode=pytest.ExitCode.USAGE_ERROR,
        )
