"""Test stratify-benchmark happy against hand-computed hap.py extended.csv files."""

import logging
import sys
from pathlib import Path

import pytest

from precision_toolkit.cli.stratify_benchmark import main

HEADER = "Type,Subtype,Subset,Filter,Genotype,QQ.Field,QQ,TRUTH.TP,TRUTH.FN,"
HEADER += "QUERY.TP,QUERY.FP,QUERY.UNK\n"


def run(mp: pytest.MonkeyPatch, tmp_path: Path, *files: str, extra: tuple = ()) -> list:
    """Write each file's rows after HEADER, run the CLI and return the output lines."""
    inputs = [tmp_path / f"{index}.csv" for index in range(len(files))]
    for path, rows in zip(inputs, files, strict=True):
        path.write_text(HEADER + rows)
    output = tmp_path / "out.tsv"
    argv = ["stratify-benchmark", "happy", "--inputs", *map(str, inputs)]
    mp.setattr(sys, "argv", [*argv, "--output", str(output), *extra])
    main()
    return output.read_text().splitlines()


def test_counts_are_pooled_before_metrics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Pooled low SNP recall is 2/4, not a per-sample mean; het rows are ignored."""
    lines = run(
        monkeypatch,
        tmp_path,
        "SNP,*,*,ALL,*,QUAL,*,3,1,3,1,4\nSNP,*,low,ALL,*,QUAL,*,1,0,1,0,0\n"
        "SNP,*,low,ALL,het,QUAL,*,9,9,9,9,9\nINDEL,I1_5,low,PASS,*,QUAL,*,1,0,1,0,0\n",
        "SNP,*,*,ALL,*,QUAL,*,2,2,2,1,0\nSNP,*,low,ALL,*,QUAL,*,1,2,1,1,0\n",
    )
    assert lines == [
        (
            "Subset\tType\tSubtype\tFilter\tTRUTH.TP\tTRUTH.FN\tQUERY.TP\tQUERY.FP\t"
            "QUERY.UNK\tRecall\tPrecision\tF1"
        ),
        "*\tSNP\t*\tALL\t5\t3\t5\t2\t4\t62.50%\t71.43%\t66.67%",
        "low\tSNP\t*\tALL\t2\t2\t2\t1\t0\t50.00%\t66.67%\t57.14%",
        "low\tINDEL\tI1_5\tPASS\t1\t0\t1\t0\t0\t100.00%\t100.00%\t100.00%",
    ]


def test_not_applicable_metrics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No truth or query calls give NA; F1 is 0 when both are 0; NA is a valid name."""
    counts = {"truth": "0,2,0,0,1", "query": "0,0,0,3,0", "none": "0,0,0,0,0"}
    counts |= {"zero": "0,1,0,1,0", "NA": "1,0,1,0,0", "NULL": "1,0,1,0,0"}
    rows = "".join(f"SNP,*,{name},ALL,*,QUAL,*,{c}\n" for name, c in counts.items())
    lines = run(monkeypatch, tmp_path, rows, extra=("--decimals", "0"))
    metrics = {line.split("\t")[0]: line.split("\t")[9:] for line in lines}
    assert metrics["truth"] == ["0%", "NA", "NA"]
    assert metrics["query"] == ["NA", "0%", "NA"]
    assert metrics["none"] == ["NA", "NA", "NA"]
    assert metrics["zero"] == ["0%", "0%", "0%"]
    assert metrics["NA"] == metrics["NULL"] == ["100%", "100%", "100%"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "Cannot read hap.py output"),
        ("", "Cannot read hap.py output"),
        ("\xff\xfe\n", "Cannot read hap.py output"),
        ("Type,Filter,TRUTH.TP\nSNP,ALL,1\n", "missing Subset, Subtype"),
        *[
            (HEADER + f"SNP,*,*,ALL,*,QUAL,*,{count},0,1,1,0\n", "integers >= 0")
            for count in ["x", "-1", "1.5", "", "inf"]
        ],
        (HEADER, "needs Genotype * rows"),
        (HEADER + "SNP,*,*,ALL,het,QUAL,*,1,0,1,1,0\n", "needs Genotype * rows"),
    ],
)
def test_invalid_input_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    content: str | None,
    message: str,
) -> None:
    """Missing, empty, unrecognized or malformed hap.py output exits 1."""
    path = tmp_path / "a.csv"
    if content is not None:
        path.write_bytes(content.encode("latin-1"))
    argv = ["stratify-benchmark", "happy", "--inputs", str(path), "--output"]
    monkeypatch.setattr(sys, "argv", [*argv, str(tmp_path / "out.tsv")])
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit, match="1"):
        main()
    assert message in caplog.text
    assert not (tmp_path / "out.tsv").exists()


@pytest.mark.parametrize(
    ("engine", "extra", "message"),
    [
        ("truvari", [], "invalid choice"),
        ("HAPPY", [], "invalid choice"),
        ("happy", ["--decimals", "-1"], "--decimals must be >= 0, not -1"),
    ],
)
def test_invalid_arguments_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    engine: str,
    extra: list[str],
    message: str,
) -> None:
    """Unsupported engines and negative decimals exit 2 before any input is read."""
    argv = ["stratify-benchmark", engine, "--inputs", "a", "--output", "b", *extra]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit, match="2"):
        main()
    assert message in capsys.readouterr().err
