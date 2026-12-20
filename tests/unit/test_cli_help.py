"""Tests that every packaged command prints its help under its own name."""

import importlib
import sys
import tomllib
from pathlib import Path

import pytest

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
ALL_SCRIPTS = tomllib.loads(PYPROJECT.read_text())["project"]["scripts"]
SCRIPTS = {
    name: target
    for name, target in ALL_SCRIPTS.items()
    if target.startswith("precision_toolkit.cli.")
}


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_help_exits_cleanly_under_command_name(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``<command> -h`` exits 0 and its usage line names the command."""
    module_name, function_name = SCRIPTS[name].split(":")
    main = getattr(importlib.import_module(module_name), function_name)
    monkeypatch.setattr(sys, "argv", [name, "-h"])

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.startswith(f"usage: {name} ")
