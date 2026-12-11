"""Tests that enforce repository conventions for console scripts and Nextflow params."""

import ast
import re
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_DIR = REPO_ROOT / "src" / "precision_toolkit" / "cli"
CLI_MODULES = sorted(p for p in CLI_DIR.glob("*.py") if p.name != "__init__.py")
NEXTFLOW_SOURCES = sorted(
    [REPO_ROOT / "main.nf", *REPO_ROOT.glob("workflows/*.nf")]
    + list(REPO_ROOT.glob("subworkflows/*/main.nf"))
    + list(REPO_ROOT.glob("modules/*/main.nf"))
)
PROCESS_SOURCES = sorted(REPO_ROOT.glob("modules/*/main.nf"))
BLOCK = re.DOTALL | re.MULTILINE


def _console_scripts() -> dict[str, str]:
    """Return ``[project.scripts]`` from ``pyproject.toml``."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["scripts"]


def _read(path: Path) -> str:
    """Return the UTF-8 text of ``path``."""
    return path.read_text(encoding="utf-8")


def _params() -> list[str]:
    """Return the top-level parameter names declared in ``nextflow.config``."""
    block = re.search(
        r"^params \{(.*?)^\}",
        _read(REPO_ROOT / "nextflow.config"),
        re.DOTALL | re.MULTILINE,
    )
    assert block is not None, "nextflow.config has no params block"
    return re.findall(r"^ {4}(\w+)\s*[={]", block.group(1), re.MULTILINE)


def _help_message() -> str:
    """Return the body of ``helpMessage()`` in ``main.nf``."""
    body = re.search(
        r"def helpMessage\(\)(.*?)^\}",
        _read(REPO_ROOT / "main.nf"),
        re.DOTALL | re.MULTILINE,
    )
    assert body is not None, "main.nf has no helpMessage()"
    return body.group(1)


@pytest.mark.parametrize("module", CLI_MODULES, ids=lambda p: p.stem)
def test_cli_module_has_usage_docstring_and_typed_main(module: Path) -> None:
    """Each CLI module documents its usage and exposes ``main() -> None``."""
    tree = ast.parse(_read(module))
    assert ast.get_docstring(tree), f"{module.name}: add a module docstring with usage"
    mains = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "main"
    ]
    assert mains, f"{module.name}: define a top-level main() -> None"
    main = mains[0]
    assert not main.args.args, f"{module.name}: main() takes no arguments; use argparse"
    assert isinstance(main.returns, ast.Constant) and main.returns.value is None, (
        f"{module.name}: annotate main() -> None"
    )


@pytest.mark.parametrize("module", CLI_MODULES, ids=lambda p: p.stem)
def test_cli_module_is_registered_as_kebab_case_script(module: Path) -> None:
    """Each CLI module is a ``[project.scripts]`` entry named in kebab-case."""
    name = module.stem.replace("_", "-")
    target = f"precision_toolkit.cli.{module.stem}:main"
    assert _console_scripts().get(name) == target, (
        f'add `{name} = "{target}"` to [project.scripts] in pyproject.toml, '
        "then run `uv lock`"
    )


def test_console_scripts_point_at_cli_modules() -> None:
    """Every package console script targets ``main`` in a ``cli`` module."""
    for name, target in _console_scripts().items():
        if not target.startswith("precision_toolkit."):
            continue
        module = target.removeprefix("precision_toolkit.cli.").removesuffix(":main")
        assert target == f"precision_toolkit.cli.{module}:main", (
            f"{name}: console scripts must target precision_toolkit.cli.<module>:main"
        )
        assert module.replace("_", "-") == name, f"{name}: name must match {module}"


@pytest.mark.parametrize("script", sorted(_console_scripts()))
def test_user_facing_script_is_documented(script: str) -> None:
    """Scripts not called by a Nextflow process appear in the README and a manual."""
    if any(script in _read(path) for path in PROCESS_SOURCES):
        return
    vendored = _console_scripts()[script].startswith("third_party.")
    manual = "docs/third_party" if vendored else "docs/standalone_utilities"
    for doc in ("README.md", f"{manual}/README.md"):
        assert script in _read(REPO_ROOT / doc), f"document `{script}` in {doc}"


@pytest.mark.parametrize(
    "source", NEXTFLOW_SOURCES, ids=lambda p: str(p.relative_to(REPO_ROOT))
)
def test_nextflow_calls_console_scripts_not_python_files(source: Path) -> None:
    """Nextflow runs packaged console scripts, never ``python path/to/file.py``."""
    calls = re.findall(r"\bpython[0-9.]*\s+\S+\.py\b", _read(source))
    assert not calls, (
        f"{calls}: register a console script in pyproject.toml and call it by name"
    )


@pytest.mark.parametrize("param", _params())
def test_param_is_in_help_message_and_manual(param: str) -> None:
    """Every ``params`` entry appears in ``helpMessage()`` and a user manual."""
    flag = f"--{param}"
    assert re.search(rf"{re.escape(flag)}\b", _help_message()), (
        f"describe {flag} in helpMessage() in main.nf"
    )
    manuals = [REPO_ROOT / "README.md", *REPO_ROOT.glob("docs/workflows/*.md")]
    assert any(re.search(rf"{re.escape(flag)}\b", _read(m)) for m in manuals), (
        f"document {flag} in README.md or the matching docs/workflows/*.md"
    )
