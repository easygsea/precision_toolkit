"""Tests that run src/check.sh end to end with a fake uv.

The fake uv records the pre-commit SKIP list and pytest calls, and fails pytest with
the JUnit report a test gives it. It hands the PNG-only classifier to the real Python,
so check.sh's own pass, warn or fail decision is what is tested.
"""

import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

CHECK_SCRIPT = Path(__file__).resolve().parents[2] / "src/check.sh"
SYSTEM_PATH = "/usr/bin:/bin"
BASH = shutil.which("bash", path=SYSTEM_PATH) or "/bin/bash"
SYSTEM_TOOLS = ("cat", "cp", "dirname", "grep", "mktemp", "rm", "tail")

FAKE_UV = """#!/bin/sh
shift 2
case "$1" in
  pre-commit)
    printf '%s' "${SKIP:-}" > "$FAKE_LOG_DIR/pre-commit-skip"
    echo 'Other hook........(no files to check)Skipped'
    for hook in nextflow-lint ty ruff-check uv-audit; do
      case ",${SKIP:-}," in *",$hook,"*) echo "$hook........Skipped" ;; esac
    done
    exit "${FAKE_PRE_COMMIT_EXIT:-0}" ;;
  python) shift; exec "$FAKE_PYTHON" "$@" ;;
esac
echo "$*" >> "$FAKE_LOG_DIR/pytest-calls"
case "$*" in *tests/ci*) unset FAKE_JUNIT ;; esac
for arg; do
  case "$arg" in --junit-xml=*) report="${arg#--junit-xml=}" ;; esac
done
if [ -z "${FAKE_JUNIT:-}" ]; then
  echo '<testsuites><testsuite/></testsuites>' > "$report"
  exit 0
fi
cp "$FAKE_JUNIT" "$report"
echo 'FAILED tests/standalone/test_plot_dragen_metrics.py::t'
exit "${FAKE_PYTEST_EXIT:-1}"
"""

PNG_MISMATCH = (
    '<testcase classname="tests.standalone.test_plot_dragen_metrics" name="t[a]">'
    '<failure message="AssertionError: checksum mismatch: a.png, b.png">tb</failure>'
    "</testcase>"
)
REAL_FAILURE = (
    '<testcase classname="tests.standalone.test_plot_dragen_metrics" name="t[b]">'
    '<failure message="AssertionError: assert 0 != 0">tb</failure></testcase>'
)
SETUP_ERROR = (
    '<testcase classname="tests.unit.test_x" name="t">'
    '<error message="failed on setup">tb</error></testcase>'
)


def junit(*cases: str) -> str:
    """Wrap test cases in a pytest-style JUnit report."""
    return f"<testsuites><testsuite>{''.join(cases)}</testsuite></testsuites>"


def run_check(
    tmp_path: Path,
    *args: str,
    failing_report: str | None = None,
    with_uv: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run check.sh without nextflow; pytest fails with ``failing_report`` if given.

    PATH holds only the fake uv and links to SYSTEM_TOOLS, so a real uv or nextflow
    installed in /usr/bin or /bin, as in the release image, is never found.
    """
    env = dict(env or {})
    tools = tmp_path / "system-bin"
    tools.mkdir()
    for name in SYSTEM_TOOLS:
        found = shutil.which(name, path=SYSTEM_PATH)
        assert found, f"{name} not found on {SYSTEM_PATH}"
        (tools / name).symlink_to(found)
    fake_uv = tmp_path / "bin/uv"
    fake_uv.parent.mkdir()
    fake_uv.write_text(FAKE_UV)
    fake_uv.chmod(fake_uv.stat().st_mode | stat.S_IXUSR)
    if failing_report is not None:
        env["FAKE_JUNIT"] = str(tmp_path / "report.xml")
        (tmp_path / "report.xml").write_text(failing_report)
    env |= {
        "PATH": f"{fake_uv.parent}:{tools}" if with_uv else str(tools),
        "HOME": str(tmp_path),
        "FAKE_LOG_DIR": str(tmp_path),
        "FAKE_PYTHON": sys.executable,
    }
    return subprocess.run(
        [BASH, str(CHECK_SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("args", "first_tests"),
    [((), "tests/standalone/ tests/unit/"), (("--quick",), "tests/unit")],
    ids=["default", "quick"],
)
def test_passing_run(tmp_path: Path, args: tuple[str, ...], first_tests: str) -> None:
    """A passing run exits 0, runs the right tests, and never skips nextflow-lint."""
    result = run_check(tmp_path, *args)

    assert result.returncode == 0, result.stdout
    assert "Summary: 0 failed, 0 warned, 0 skipped" in result.stdout
    assert (tmp_path / "pre-commit-skip").read_text() == ""
    first, second = (tmp_path / "pytest-calls").read_text().splitlines()
    assert first.startswith(f"pytest {first_tests} --no-cov")
    assert second.startswith("pytest tests/ci --no-cov")
    assert " -n 4 " in second
    assert " -n " not in first


def test_failing_pre_commit_fails_and_later_steps_still_run(tmp_path: Path) -> None:
    """A failing pre-commit fails the check without stopping the test steps."""
    result = run_check(tmp_path, env={"FAKE_PRE_COMMIT_EXIT": "1"})

    assert result.returncode == 1
    assert "FAIL: pre-commit" in result.stdout
    assert len((tmp_path / "pytest-calls").read_text().splitlines()) == 2


def test_skipped_tests_are_counted_with_hook_skips(tmp_path: Path) -> None:
    """Report skipped cases without failing an otherwise successful suite."""
    skipped = '<testcase name="example"><skipped/></testcase>'
    result = run_check(
        tmp_path,
        failing_report=junit(skipped, skipped, '<testcase name="passed"/>'),
        env={"FAKE_PYTEST_EXIT": "0", "SKIP": "nextflow-lint"},
    )
    assert result.returncode == 0, result.stdout
    assert "SKIP standalone and unit tests (2 tests skipped)" in result.stdout
    assert "Summary: 0 failed, 0 warned, 3 skipped" in result.stdout


@pytest.mark.parametrize("env", [{}, {"CI": "true"}, {"PT_CHECK_VERBOSE": "1"}])
def test_only_png_mismatches_warn(tmp_path: Path, env: dict[str, str]) -> None:
    """PNG checksum mismatches alone are a warning, and the check exits 0."""
    report = junit(PNG_MISMATCH, '<testcase name="other"><skipped/></testcase>')
    result = run_check(tmp_path, failing_report=report, env=env)

    assert result.returncode == 0, result.stdout
    assert "Summary: 0 failed, 1 warned, 1 skipped" in result.stdout
    assert ("FAILED tests/" in result.stdout) == bool(env)


@pytest.mark.parametrize(
    ("report", "env"),
    [
        (junit(PNG_MISMATCH, REAL_FAILURE), {}),
        (junit(REAL_FAILURE), {}),
        (junit(PNG_MISMATCH.replace("b.png", "metrics.csv")), {}),
        (junit(PNG_MISMATCH, SETUP_ERROR), {}),
        ("", {}),
        ("<testsuites>", {"FAKE_PYTEST_EXIT": "0"}),
        (junit(PNG_MISMATCH), {"PT_STRICT_PLOTS": "1"}),
        (junit(PNG_MISMATCH), {"FAKE_PYTEST_EXIT": "2"}),
    ],
    ids=[
        "PNG mismatch plus a real failure",
        "non-checksum failure in a plot test",
        "CSV checksum mismatch",
        "PNG mismatch plus a setup error",
        "empty report after a pytest crash",
        "malformed report after successful pytest",
        "PNG mismatch with PT_STRICT_PLOTS=1",
        "PNG mismatch in an interrupted run",
    ],
)
def test_other_test_failures_fail(
    tmp_path: Path, report: str, env: dict[str, str]
) -> None:
    """Anything but PNG-only mismatches, or any with strict plots, fails the check."""
    result = run_check(tmp_path, failing_report=report, env=env)

    assert result.returncode == 1
    assert "FAIL standalone and unit tests" in result.stdout
    assert "WARN" not in result.stdout


@pytest.mark.parametrize(
    ("args", "with_uv", "exit_code", "message"),
    [
        (("--fast",), True, 2, "usage:"),
        (("--quick", "--fast"), True, 2, "usage:"),
        ((), False, 1, "uv is required"),
    ],
    ids=["unknown argument", "extra argument", "missing uv"],
)
def test_usage_errors_stop_before_any_step(
    tmp_path: Path, args: tuple[str, ...], with_uv: bool, exit_code: int, message: str
) -> None:
    """An unknown argument or a missing uv stops check.sh before it runs anything."""
    result = run_check(tmp_path, *args, with_uv=with_uv)

    assert result.returncode == exit_code
    assert message in result.stderr
    assert not (tmp_path / "pytest-calls").exists()


@pytest.mark.parametrize(
    ("skip", "skipped"),
    [
        ("nextflow-lint", 1),
        ("ty,nextflow-lint", 2),
        ("nextflow-lint-x", 0),
        ("ruff-check,uv-audit,ruff-check", 2),
    ],
)
def test_explicit_hook_skips_are_reported(
    tmp_path: Path, skip: str, skipped: int
) -> None:
    """SKIP naming the exact hook id is passed to pre-commit and reported as a skip."""
    result = run_check(tmp_path, "--quick", env={"SKIP": skip})

    assert (tmp_path / "pre-commit-skip").read_text() == skip
    assert f"Summary: 0 failed, 0 warned, {skipped} skipped" in result.stdout
    if skipped:
        for hook in set(skip.split(",")):
            assert f"SKIP {hook}" in result.stdout
