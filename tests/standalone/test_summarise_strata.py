"""Test summarise-strata against hand-computed hap.py extended.csv files."""

import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from precision_toolkit.cli.summarise_strata import main

HEADER = "Type,Subtype,Subset,Filter,Genotype,QQ.Field,QQ,TRUTH.TOTAL,TRUTH.TP,"
HEADER += "TRUTH.FN,QUERY.TOTAL,QUERY.TP,QUERY.FP\n"
SAMPLE1 = (
    "SNP,*,*,PASS,*,QUAL,*,4,3,1,4,3,1\n"
    "SNP,*,low,PASS,*,QUAL,*,2,1,1,1,1,0\n"
    "SNP,*,low,PASS,het,QUAL,*,9,9,9,9,9,9\n"
    "SNP,*,low,ALL,*,QUAL,*,2,2,0,3,2,1\n"
    "INDEL,*,*,PASS,*,QUAL,*,3,3,0,3,3,0\n"
    "INDEL,C1_5,*,PASS,*,QUAL,*,1,1,0,0,0,0\n"
    "INDEL,I16_25,*,PASS,*,QUAL,*,1,1,0,1,1,0\n"
    "INDEL,D1_5,*,PASS,*,QUAL,*,1,1,0,1,1,0\n"
    "INDEL,I1_5,*,PASS,*,QUAL,*,1,1,0,1,1,0\n"
)
SAMPLE2 = (
    "SNP,*,*,PASS,*,QUAL,*,4,2,2,3,2,1\n"
    "SNP,*,low,PASS,*,QUAL,*,2,0,2,0,0,0\n"
    "SNP,*,high,PASS,*,QUAL,*,1,0,1,1,0,1\n"
)


def run(mp: pytest.MonkeyPatch, tmp_path: Path, files: dict, *extra: str) -> Path:
    """Write each file's rows after HEADER, run the CLI and return the workbook."""
    for name, rows in files.items():
        (tmp_path / name).write_text(HEADER + rows)
    output = tmp_path / "report.xlsx"
    inputs = [str(tmp_path / name) for name in files]
    argv = ["summarise-strata", *inputs, "--output", str(output), *extra]
    mp.setattr(sys, "argv", argv)
    main()
    return output


def rows(sheet: Worksheet) -> list[tuple]:
    """Return a sheet's values row by row."""
    return list(sheet.iter_rows(values_only=True))


def test_counts_are_pooled_and_charted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Combined sums counts before metrics; charts use pooled PASS rows only."""
    files = {"s1.raw.extended.csv": SAMPLE1, "s2.raw.extended.csv": SAMPLE2}
    output = run(monkeypatch, tmp_path, files, "--label", "raw", "--min-truth", "1")
    book = load_workbook(output)
    metrics = rows(book["Metrics"])
    assert metrics[0][:5] == ("Sample", "Type", "Subtype", "Subset", "Filter")
    assert {row[0] for row in metrics[1:]} == {"s1", "s2", "combined"}
    combined = {row[1:5]: row[5:] for row in metrics if row[0] == "combined"}
    assert combined["SNP", "*", "low", "PASS"] == (4, 1, 3, 1, 1, 0, 0.25, 1.0, 0.4)
    s2_low = next(row for row in metrics if row[0] == "s2" and row[3] == "low")
    assert s2_low[-3:] == (0.0, None, None)
    s2_high = next(row for row in metrics if row[0] == "s2" and row[3] == "high")
    assert s2_high[-3:] == (0.0, 0.0, None)
    assert len(book["Charts"]._charts) == 3
    charts = [row for row in rows(book["Charts"]) if row[0] is not None]
    titles = [row[0] for row in charts if row[1] == "Truth variants"]
    charts = [row[0] if row[1] == "Truth variants" else row for row in charts]
    assert titles == [
        "SNP by stratum, PASS",
        "INDEL by stratum, PASS",
        "INDEL by size, whole genome, PASS",
    ]
    assert ("low", 4, 3, 0, 0.75, 0.0) in charts
    sizes = [row[0] for row in charts[charts.index(titles[2]) + 1 :]]
    assert sizes == ["Del 1-5 bp", "Ins 1-5 bp", "Ins 16-25 bp", "Complex 1-5 bp"]


def test_single_sample_and_min_truth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """One sample has no combined rows; rows under --min-truth are not charted."""
    files = {"s1.extended.csv": SAMPLE1}
    output = run(monkeypatch, tmp_path, files, "--min-truth", "4")
    book = load_workbook(output)
    assert {row[0] for row in rows(book["Metrics"])[1:]} == {"s1"}
    charted = [row[0] for row in rows(book["Charts"])[2:] if row[0]]
    assert charted == ["SNP by stratum, PASS", "Whole genome"]


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"combined.extended.csv": SAMPLE1, "s.csv": SAMPLE2}, "'combined'"),
        ({"s.raw.extended.csv": SAMPLE1, "s.extended.csv": SAMPLE2}, "'s'"),
        ({"s.csv": "SNP,*,*,PASS,*,QUAL,*,1,x,0,1,1,0\n"}, "integer counts"),
    ],
)
def test_invalid_input_exits_1(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    files: dict,
    message: str,
) -> None:
    """Reserved or duplicate sample names and non-integer counts exit 1."""
    extra = ("--label", "raw") if "s.raw.extended.csv" in files else ()
    with pytest.raises(SystemExit) as exit_info:
        run(monkeypatch, tmp_path, files, *extra)
    assert exit_info.value.code == 1
    assert message in caplog.text


def test_summary_csv_is_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A summary.csv lacks the stratum columns."""
    (tmp_path / "s.summary.csv").write_text("Type,Filter,TRUTH.TOTAL\nSNP,PASS,1\n")
    argv = ["summarise-strata", str(tmp_path / "s.summary.csv")]
    monkeypatch.setattr(sys, "argv", [*argv, "--output", str(tmp_path / "r.xlsx")])
    with pytest.raises(SystemExit):
        main()
    assert "missing Subtype" in caplog.text
