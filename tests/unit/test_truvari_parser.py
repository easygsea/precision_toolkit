"""Tests for parsing Truvari output."""

import json
from pathlib import Path

import pytest

from precision_toolkit.core.metrics.variant import VariantCallMetrics
from precision_toolkit.core.parsers.truvari import TruvariDataParser

COUNTS = {"TP-base": 8, "FN": 3, "TP-comp": 9, "FP": 4}


@pytest.mark.parametrize(
    ("summary_name", "params_name"),
    [
        ("summary.json", "params.json"),
        ("refine.variant_summary.json", "params.json"),
        ("sample.raw.summary.json", "sample.raw.params.json"),
    ],
)
@pytest.mark.parametrize(
    ("passonly", "variant_filter"), [(True, "PASS"), (False, "ALL")]
)
def test_process_truvari_output(
    tmp_path: Path,
    summary_name: str,
    params_name: str,
    passonly: bool,
    variant_filter: str,
) -> None:
    """Read the params file next to the summary and total TP + FN and TP + FP."""
    (tmp_path / summary_name).write_text(json.dumps(COUNTS))
    (tmp_path / params_name).write_text(json.dumps({"passonly": passonly}))

    result = TruvariDataParser.process_truvari_output(tmp_path / summary_name)

    assert result == [
        VariantCallMetrics(
            VariantType="SV",
            VariantCallFilter=variant_filter,
            TruthTotal=11,
            TruthTP=8,
            TruthFN=3,
            QueryTotal=13,
            QueryTP=9,
            QueryFP=4,
        )
    ]


def test_missing_params_file(tmp_path: Path) -> None:
    """Fail when there is no params file next to the summary."""
    (tmp_path / "summary.json").write_text(json.dumps(COUNTS))

    with pytest.raises(FileNotFoundError, match="params.json not found"):
        TruvariDataParser.process_truvari_output(tmp_path / "summary.json")
