"""Exercise the PR draft helper through its CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".github/scripts/create_pr.py"


def test_render_and_check(tmp_path: Path) -> None:
    """Calculate distinct risk levels and retain the highest validation scope."""
    draft = [
        "#7",
        "Compare counts.",
        "two-way",
        "Reports",
        [
            [
                "Missing rows. Check totals.",
                4,
                3,
                2,
                "Formal Functional Testing: A | B",
            ],
            ["Missing label. Inspect header.", 1, 1, 1, "None"],
        ],
    ]
    result = subprocess.run(
        [sys.executable, SCRIPT],
        input=json.dumps(draft),
        text=True,
        capture_output=True,
        check=True,
    )
    assert f"Closes {draft[0]}" in result.stdout
    assert "20 (High Risk)" in result.stdout
    assert "2 (Low Risk)" in result.stdout
    assert r"Formal Functional Testing: A \| B" in result.stdout
    assert "**Maximum revalidation/reverification required:** Formal" in result.stdout
    assert "### Risk 2:" in result.stdout
    assert "- [ ]" in result.stdout
    path = tmp_path / "BODY.md"
    path.write_text(result.stdout)
    subprocess.run([sys.executable, SCRIPT, path], check=True)


@pytest.mark.parametrize(
    "risk", [[], ["Bad", 0, 1, 1, "None"], ["Bad", 1, 2, 3, "CMS validation"]]
)
def test_invalid_input(risk: list[object]) -> None:
    """Never emit a partial draft on invalid input."""
    result = subprocess.run(
        [sys.executable, SCRIPT],
        check=False,
        input=json.dumps(["#7", "Summary", "one-way", "Reports", [risk]]),
        text=True,
        capture_output=True,
    )
    assert result.returncode == 1
    assert result.stderr
    assert not result.stdout
