"""Tests for the Check workflow summary and annotation script."""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".github/scripts/check_summary.py"
WORKFLOW = REPO_ROOT / ".github/workflows/check.yml"

JUNIT_WITH_FAILURES = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="pytest" tests="4">
    <testcase classname="signal_correlation" name="exit code should be 0"/>
    <testcase classname="signal_correlation" name="output.tsv should have md5sum abc">
      <failure message="md5 mismatch: got def">long traceback</failure>
    </testcase>
    <testcase classname="dragen" name="plot, %done: ok">
      <error>Process exited with 1
second line</error>
    </testcase>
    <testcase classname="dragen" name="optional">
      <skipped message="not run"/>
    </testcase>
  </testsuite>
</testsuites>
"""

JUNIT_ALL_PASS = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="1">
  <testcase classname="a" name="b"/>
</testsuite></testsuites>
"""

CHECK_LOG = """SKIP nextflow-lint hook (nextflow not installed)
==> pre-commit
PASS pre-commit
==> standalone and unit tests
FAILED tests/standalone/test_plot.py::test_plot[a]
WARN standalone and unit tests (only PNG checksum mismatches; expected outside)
==> CI safeguard tests
--- last 60 lines (PT_CHECK_VERBOSE=1 for all) ---
noise that should not be summarized
FAIL CI safeguard tests

Summary: 1 failed, 1 warned, 1 skipped
WARN: standalone and unit tests
SKIP: nextflow-lint hook
FAIL: CI safeguard tests
"""


def run_summary(kind: str, report: Path, summary: Path) -> list[str]:
    """Run the script and return the annotation lines it prints."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), kind, str(report), "--summary", str(summary)],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.splitlines()


@pytest.fixture
def summary(tmp_path: Path) -> Path:
    """Return a summary path that does not exist yet."""
    return tmp_path / "summary.md"


def test_junit_failures_are_summarized_and_annotated(
    tmp_path: Path, summary: Path
) -> None:
    """Failed and errored cases appear in the summary and as error annotations."""
    report = tmp_path / "report.xml"
    report.write_text(JUNIT_WITH_FAILURES)

    annotations = run_summary("junit", report, summary)

    text = summary.read_text()
    assert "4 tests: 1 passed, 2 failed, 1 skipped." in text
    assert "md5 mismatch: got def" in text
    assert "long traceback" not in text
    assert annotations == [
        (
            "::error title=signal_correlation%3A%3Aoutput.tsv should have md5sum abc"
            "::md5 mismatch: got def"
        ),
        "::error title=dragen%3A%3Aplot%2C %25done%3A ok::Process exited with 1",
    ]


def test_junit_all_pass_has_no_annotations(tmp_path: Path, summary: Path) -> None:
    """A passing report produces totals and no annotations."""
    report = tmp_path / "report.xml"
    report.write_text(JUNIT_ALL_PASS)

    assert run_summary("junit", report, summary) == []
    assert "1 tests: 1 passed, 0 failed, 0 skipped." in summary.read_text()


@pytest.mark.parametrize("kind", ["junit", "check-log"])
def test_missing_report_fails(kind: str, tmp_path: Path, summary: Path) -> None:
    """Missing evidence must fail the step even when the test command exited zero."""
    with pytest.raises(subprocess.CalledProcessError) as exc:
        run_summary(kind, tmp_path / "absent", summary)

    assert exc.value.returncode == 1
    assert exc.value.stdout.startswith("::error ")
    assert "was produced" in summary.read_text()


def test_junit_annotations_are_capped(tmp_path: Path, summary: Path) -> None:
    """At most ten error annotations are printed, the per-step GitHub limit."""
    cases = "".join(
        f'<testcase classname="c" name="t{i}"><failure message="m"/></testcase>'
        for i in range(25)
    )
    report = tmp_path / "report.xml"
    report.write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")

    assert len(run_summary("junit", report, summary)) == 10
    assert "25 tests: 0 passed, 25 failed, 0 skipped." in summary.read_text()


def test_check_log_keeps_status_lines_only(tmp_path: Path, summary: Path) -> None:
    """The check.sh summary keeps status and failed-test lines, not log noise."""
    log = tmp_path / "check.log"
    log.write_text(CHECK_LOG)

    annotations = run_summary("check-log", log, summary)

    text = summary.read_text()
    assert "PASS pre-commit" in text
    assert "FAILED tests/standalone/test_plot.py::test_plot[a]" in text
    assert "Summary: 1 failed, 1 warned, 1 skipped" in text
    assert "noise that should not be summarized" not in text
    assert [line.split("::")[1] for line in annotations] == [
        "warning title=check.sh SKIP",
        "warning title=check.sh WARN",
        "error title=check.sh FAIL",
    ]


def test_check_workflow_publishes_summaries_even_on_failure() -> None:
    """Each runner must publish evidence even after a failed test command."""
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    for job, mode in (("lint-and-python-tests", "check-log"), ("suite", "junit")):
        steps = jobs[job]["steps"]
        assert any(
            step.get("if") == "always()"
            and f"check_summary.py {mode}" in step.get("run", "")
            for step in steps
        )
    assert any(
        step.get("if") == "always()" and "upload-artifact" in step.get("uses", "")
        for step in jobs["suite"]["steps"]
    )
    assert jobs["suite"]["strategy"]["fail-fast"] is False
    gate = jobs["workflow-tests"]
    assert gate["if"] == "${{ !cancelled() }}"
    assert set(gate["needs"]) == {"image", "suite"}
