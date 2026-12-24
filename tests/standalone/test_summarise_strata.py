"""Test summarise-strata against hand-built hap.py extended.csv files."""

import gzip
import json
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from precision_toolkit.cli.summarise_strata import (
    DEFAULTS,
    Model,
    Sample,
    main,
    nice_scale,
    norm_subset,
)

HEADER = [
    *("Type", "Subtype", "Subset", "Filter", "Genotype", "QQ.Field", "QQ"),
    *("METRIC.Recall", "METRIC.Precision", "METRIC.Frac_NA", "METRIC.F1_Score"),
    *("TRUTH.TOTAL", "TRUTH.TP", "TRUTH.FN", "QUERY.TOTAL", "QUERY.TP", "QUERY.FP"),
    *("QUERY.UNK", "FP.gt", "FP.al"),
]
WHOLE = [
    ("SNP", "*", "*", "PASS", 1000, 990, 980, 10),
    ("SNP", "*", "*", "ALL", 1000, 995, 985, 40),
    ("INDEL", "*", "*", "PASS", 500, 480, 470, 20),
    ("INDEL", "*", "*", "ALL", 500, 485, 475, 50),
]
REGIONS = [
    ("GRCh38_notinalldifficultregions", 800, 795, 790, 2),
    ("GRCh38_AllTandemRepeatsandHomopolymers_slop5", 150, 140, 135, 6),
    ("GRCh38_alllowmapandsegdupregions", 120, 110, 100, 5),
    ("GRCh38_segdups", 50, 45, 44, 2),
    ("GRCh38_gc15_slop50", 200, 195, 190, 1),
    ("GRCh38_gc15to20_slop50", 200, 194, 190, 2),
    ("GRCh38_gc20to25_slop50", 200, 193, 190, 3),
    ("GRCh38_gc85_slop50", 200, 192, 190, 4),
]
SIZES = [("D1_5", 200, 195, 190, 5), ("I1_5", 150, 140, 138, 4)]
SIZES += [("D50_PLUS", 10, 5, 5, 1), ("I6_15", 120, 115, 110, 3)]


def line(kind: str, subtype: str, subset: str, filt: str, *counts: int) -> list:
    """Return one Genotype * row with metrics computed from its counts."""
    total, tp, qtp, qfp = counts
    recall = tp / total if total else 0
    precision = qtp / (qtp + qfp) if qtp + qfp else 0
    f1 = 2 * recall * precision / (recall + precision) if recall + precision else ""
    ids = [kind, subtype, subset, filt, "*", "QUAL", "*"]
    counts_out = [total, tp, total - tp, qtp + qfp, qtp, qfp, 0, 0, 0]
    return [*ids, recall, precision, 0, f1, *counts_out]


def extended(scale: int = 1) -> list[list]:
    """Return extended.csv rows; ``scale`` multiplies the truth counts."""
    rows = [line(*w[:4], *(c * scale for c in w[4:])) for w in WHOLE]
    for kind in ("SNP", "INDEL"):
        for subset, *counts in REGIONS:
            rows.append(line(kind, "*", subset, "PASS", *(c * scale for c in counts)))
    for subtype, *counts in SIZES:
        rows.append(line("INDEL", subtype, "*", "PASS", *(c * scale for c in counts)))
    rows.append(["SNP", "*", "*", "PASS", "het", "QUAL", "*", 1, 1, 0, 1])
    rows[-1] += [9] * 9
    return rows


def write(path: Path, rows: list[list], header: list[str] = HEADER) -> Path:
    """Write ``rows`` under ``header`` as CSV, gzipped for a .gz name."""
    text = "\n".join(",".join(map(str, r)) for r in [header, *rows]) + "\n"
    if path.suffix == ".gz":
        path.write_bytes(gzip.compress(text.encode()))
    else:
        path.write_text(text)
    return path


def run(mp: pytest.MonkeyPatch, *argv: str | Path) -> None:
    """Run the CLI with ``argv``."""
    mp.setattr(sys, "argv", ["summarise-strata", *map(str, argv)])
    main()


def test_two_samples_build_every_tab(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Sample tabs copy hap.py rows; combined pools them with live formulas."""
    a = write(tmp_path / "s1.raw.extended.csv", extended())
    b = write(tmp_path / "s2.raw.extended.csv.gz", extended(2))
    output = tmp_path / "out" / "report.xlsx"
    run(monkeypatch, a, b, "--label", "raw", "--output", output, "--min-truth", "40")
    book = load_workbook(output)
    assert book.sheetnames == ["s1", "s2", "combined", "Charts", "Chart data"]
    assert book.active.title == "Charts"
    s1 = list(book["s1"].iter_rows(values_only=True))
    assert list(s1[0]) == HEADER
    assert len(s1) == len(extended()) + 1
    combined = book["combined"]
    heads = [c.value for c in combined[1]]
    assert heads[:4] == ["Type", "Subtype", "Subset", "Filter"]
    assert "METRIC.Recall.s2_minus_s1" in heads
    total = heads.index("TRUTH.TOTAL.combined") + 1
    tp, recall = heads.index("TRUTH.TP.combined"), heads.index("METRIC.Recall.combined")
    row = [c.value for c in combined[2]]
    assert row[0] == "='s1'!A2"
    assert row[total - 1].startswith("=SUM(")
    assert "/" in row[recall] and combined.cell(1, tp + 1).value == "TRUTH.TP.combined"
    het_rows = 1
    assert combined.max_row == 1 + len(extended()) - het_rows
    charts = book["Charts"]
    titles = [c.title.tx.rich.p[0].r[0].t for c in charts._charts]
    assert [c.value for c in charts[4][1:9]] == [
        *("Variant", "Sample", "Recall", "Precision", "F1", "TP", "FN", "FP")
    ]
    tp_col = heads.index("TRUTH.TP.s1") + 1
    assert charts["G5"].value == f"=combined!{combined.cell(1, tp_col).column_letter}2"
    assert "INDEL by size: recall loss" in titles
    assert "SNP by region: F1 loss" in titles
    assert "GC content, both samples: F1 loss" in titles
    notes = [c.value for c in charts["B"] if isinstance(c.value, str)]
    assert any(
        "fewer than 40 true variants: INDEL by size: Del 50+ bp (30)" in n
        for n in notes
    )
    assert any("Not in the input files" in n and "VDJ" in n for n in notes)


def test_missing_counts_are_numeric_in_workbook(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Missing counts contribute zero to the model and to Excel formulas."""
    rows = extended()
    for column, missing in (("QUERY.FP", "."), ("TRUTH.FN", "")):
        rows[0][HEADER.index(column)] = missing
    path = write(tmp_path / "s.extended.csv", rows)
    sample = Sample("s", path)
    output = tmp_path / "report.xlsx"
    run(monkeypatch, path, "--output", output)
    sheet = load_workbook(output)["s"]
    for column in ("QUERY.FP", "TRUTH.FN"):
        assert sample.data[("SNP", "*", "*", "PASS")][column] == 0
        assert sheet.cell(2, HEADER.index(column) + 1).value == 0


def test_exact_subset_names_win_over_ambiguous_aliases(tmp_path: Path) -> None:
    """A prefixed region must never supply counts for a distinct exact match."""
    rows = [
        line("SNP", "*", name, "PASS", total, 1, 1, 0)
        for name, total in [("GRCh38_MHC", 10), ("MHC", 20)]
    ]
    model = Model([Sample("s", write(tmp_path / "s.csv", rows))])
    for name, total in [("GRCh38_MHC", 10), ("MHC", 20)]:
        key = model.key("SNP", subset=name)
        assert key is not None
        assert model.count(key, "TRUTH.TOTAL", "s") == total
    assert model.key("SNP", subset="MHC.bed.gz") is None


def test_pooled_loss_is_from_summed_counts(tmp_path: Path) -> None:
    """Unequal sample sizes and rates distinguish pooling from averaging."""
    a = Sample("a", write(tmp_path / "a.csv", extended()))
    subset = "GRCh38_alllowmapandsegdupregions"
    b = Sample(
        "b",
        write(tmp_path / "b.csv", [line("SNP", "*", subset, "PASS", 240, 120, 90, 60)]),
    )
    model = Model([a, b])
    key = model.key("SNP", subset="alllowmapandsegdupregions")
    assert key == ("SNP", "*", subset, "PASS")
    assert model.count(key, "TRUTH.TOTAL", "combined") == 360
    assert model.loss(key, "METRIC.Recall", "combined") == pytest.approx(1 - 230 / 360)
    assert model.loss(key, "METRIC.Precision", "combined") == pytest.approx(
        1 - 190 / 255
    )
    assert model.loss(key, "METRIC.Precision", "a") == pytest.approx(5 / 105)
    assert model.size_bins()["D"] == [
        ("Del 1-5 bp", "D1_5"),
        ("Del 50+ bp", "D50_PLUS"),
    ]
    gc = [label for label, _ in model.gc_bins(DEFAULTS["gc_pattern"])]
    assert gc == ["<15", "15-20", "20-25", ">85"]


def test_helpers() -> None:
    """Region names lose reference prefixes; axis scales are round."""
    assert norm_subset("GRCh38_MHC.bed.gz") == "MHC"
    assert norm_subset("CHM13v2.0_MHC") == "MHC"
    assert nice_scale(0.034) == (0.04, 0.01)
    assert nice_scale(0) == (0.01, 0.002)


def test_one_sample_has_no_combined_series(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With one sample the combined tab has no pooled columns."""
    a = write(tmp_path / "s1.extended.csv", extended())
    monkeypatch.chdir(tmp_path)
    run(monkeypatch, a, "--label", "raw", "--title", "Run 7")
    output = tmp_path / "strata_summary_raw.xlsx"
    book = load_workbook(output)
    assert book["Charts"]["B1"].value == "Run 7"
    heads = [c.value for c in book["combined"][1]]
    assert not any(str(h).endswith(".combined") for h in heads)


def test_config_and_list_subsets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--write-config writes the defaults; --list-subsets prints region names."""
    config = tmp_path / "config.json"
    run(monkeypatch, "--write-config", config)
    assert json.loads(config.read_text()) == DEFAULTS
    a = write(tmp_path / "s1.extended.csv", extended())
    run(monkeypatch, a, "--list-subsets")
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == "*"
    assert "GRCh38_segdups" in printed


@pytest.mark.parametrize(
    ("names", "rows", "header", "config", "message"),
    [
        (["combined.extended.csv"], None, HEADER, None, "is reserved"),
        (["s.raw.extended.csv", "S.extended.csv"], None, HEADER, None, "not unique"),
        (
            ["s.csv"],
            [line("SNP", "*", "x", "PASS", 1, 1, 1, 0)],
            HEADER,
            None,
            "No PASS rows",
        ),
        (
            ["s.csv"],
            [["SNP", "*", "*", "PASS", "*", "Q", "*", *[1] * 12, "x"]],
            HEADER,
            None,
            "integer counts",
        ),
        (
            ["s.summary.csv"],
            [],
            HEADER[:4] + ["TRUTH.TOTAL"],
            None,
            "missing METRIC.Recall",
        ),
        (["s.csv"], [], ["Type", "Filter", "TRUTH.TOTAL"], None, "missing Subtype"),
        (["s.csv"], None, HEADER, {"regions": [["only label"]]}, "[label, subset]"),
        (["s.csv"], None, HEADER, {"colours": []}, "Unknown setting"),
        (["s.csv"], None, HEADER, {"gc_pattern": "gc(\\d+)"}, "two groups"),
    ],
)
def test_invalid_input_exits_1(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    names: list[str],
    rows: list[list] | None,
    header: list[str],
    config: dict | None,
    message: str,
) -> None:
    """Bad names, counts, columns and config exit 1 with a clear message."""
    data = extended() if rows is None else rows
    paths = [write(tmp_path / name, data, header) for name in names]
    extra: list[str | Path] = ["--label", "raw", "--output", tmp_path / "r.xlsx"]
    if config is not None:
        (tmp_path / "c.json").write_text(json.dumps(config))
        extra += ["--config", tmp_path / "c.json"]
    with pytest.raises(SystemExit) as exit_info:
        run(monkeypatch, *paths, *extra)
    assert exit_info.value.code == 1
    assert message in caplog.text


def chart_titles(book: Workbook) -> list[str]:
    """Return the titles of the charts on the Charts tab."""
    return [c.title.tx.rich.p[0].r[0].t for c in book["Charts"]._charts]


def test_whole_number_float_counts_are_accepted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Counts written as 1000.0 read as integers; 1.5 is still refused."""
    rows = extended()
    for row in rows:
        row[11:20] = [float(v) for v in row[11:20]]
    a = write(tmp_path / "s1.extended.csv", rows)
    output = tmp_path / "r.xlsx"
    run(monkeypatch, a, "--output", output)
    assert "SNP by region: F1 loss" in chart_titles(load_workbook(output))
    sample = Sample("s1", a)
    assert sample.data[("SNP", "*", "*", "PASS")]["TRUTH.TOTAL"] == 1000
    rows[0][11] = 1.5
    with pytest.raises(ValueError, match="integer counts"):
        Sample("s1", write(tmp_path / "bad.csv", rows))


def test_long_sample_names_get_short_unique_sheets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Names over 31 characters keep their full name but get a shortened tab."""
    long = "HG002_NA24385_WGS_30x_PCRfree_rep"
    a = write(tmp_path / f"{long}1.raw.extended.csv", extended())
    b = write(tmp_path / f"{long}2.raw.extended.csv", extended(2))
    output = tmp_path / "r.xlsx"
    run(monkeypatch, a, b, "--label", "raw", "--output", output)
    book = load_workbook(output)
    first, second = long[:31], long[:29] + "~2"
    assert book.sheetnames[:2] == [first, second]
    combined = book["combined"]
    assert combined["A2"].value == f"='{first}'!A2"
    heads = [c.value for c in combined[1]]
    assert f"TRUTH.TP.{long}2" in heads
    assert f"METRIC.Recall.{long}2_minus_{long}1" in heads


def test_regions_fall_back_to_input_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With no configured region in the input, every other region is charted."""
    rows = [r for r in extended() if r[2] == "*"]
    for kind in ("SNP", "INDEL"):
        rows.append(line(kind, "*", "not_in_all_difficult", "PASS", 800, 795, 790, 2))
        rows.append(line(kind, "*", "low_mappability", "PASS", 150, 140, 135, 6))
        rows.append(line(kind, "*", "gc15to20_slop50", "PASS", 200, 194, 190, 2))
    a = write(tmp_path / "s1.extended.csv", rows)
    output = tmp_path / "r.xlsx"
    run(monkeypatch, a, "--output", output)
    book = load_workbook(output)
    assert "SNP by region: F1 loss" in chart_titles(book)
    labels = [c.value for c in book["Chart data"]["A"]]
    assert {"not_in_all_difficult", "low_mappability"} <= set(labels)
    assert "gc15to20_slop50" not in labels
    notes = [c.value for c in book["Charts"]["B"] if isinstance(c.value, str)]
    assert any("charted under their hap.py names" in n for n in notes)
    assert not any("by region" in n for n in notes if "Not in the input" in n)


def test_truth_share_is_blank_without_truth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A type with only false positives leaves its truth share blank."""
    rows = extended()
    for row in rows:
        if row[0] == "INDEL":
            row[:] = line(*row[:4], 0, 0, 0, 5)
    a = write(tmp_path / "s1.extended.csv", rows)
    output = tmp_path / "r.xlsx"
    run(monkeypatch, a, "--output", output)
    data = load_workbook(output)["Chart data"]
    head = next(
        c for r in data.iter_rows() for c in r if c.value == "INDEL truth share"
    )
    share = data.cell(head.row + 1, head.column).value
    assert share.startswith("=IF(") and '=0,"",' in share
