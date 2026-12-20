"""Test stratify-benchmark happy against hand-computed synthetic hap.py outputs."""

import csv
import gzip
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import pysam
import pytest

from precision_toolkit.cli.stratify_benchmark import main

HEADER = "##fileformat=VCFv4.2\n" + "".join(
    f'##FORMAT=<ID={i},Number=1,Type=String,Description="{i}">\n'
    for i in ("GT", "BD", "BVT")
)
COLUMNS = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tTRUTH\tQUERY\n"
NO = "./.:.:NOCALL"
SNV_TP, SNV_FN, SNV_FP = ("0/1:TP:SNP",) * 2, ("0/1:FN:SNP", NO), (NO, "0/1:FP:SNP")
INDEL_TP = ("0/1:TP:INDEL",) * 2
INDEL_FN, INDEL_FP = ("0/1:FN:INDEL", NO), (NO, "0/1:FP:INDEL")
CORRUPT_GZIP = gzip.compress(b"chr1\t0\t9\n" * 9)[:10].decode("latin-1") + "\xff" * 9
Record = tuple[str, int, str, str, tuple[str, ...]]
BASIC: list[Record] = [
    ("chr1", 101, "A", "G", SNV_TP),
    ("chr1", 121, "C", "T", SNV_TP),
    ("chr1", 141, "G", "A", SNV_FN),
    ("chr1", 161, "T", "C", SNV_FP),
    ("chr1", 171, "G", "T", SNV_FP),
    ("chr1", 181, "A", "AT", INDEL_TP),
    ("chr1", 1101, "A", "G", SNV_TP),
    ("chr1", 1201, "C", "G", SNV_FN),
    ("chr1", 1301, "T", "A", ("0/1:UNK:SNP",) * 2),
    ("chr1", 1401, "AC", "GT", ("0/1:TP:MNP",) * 2),
    ("chr1", 1501, "G", "C", ("0/1:N:SNP",) * 2),
]


def vcf(path: Path, records: Sequence[Record], columns: str = COLUMNS) -> Path:
    """Write a minimal hap.py annotated VCF."""
    body = "".join(
        f"{c}\t{p}\t.\t{r}\t{a}\t.\tPASS\t.\tGT:BD:BVT\t{chr(9).join(calls)}\n"
        for c, p, r, a, calls in records
    )
    path.write_text(HEADER + columns + body)
    return path


def strata(directory: Path, beds: dict[str, str], gz: Sequence[str] = ()) -> Path:
    """Write BED files under ``directory/beds`` and an index with relative paths."""
    (directory / "beds").mkdir(parents=True, exist_ok=True)
    lines = []
    for name, text in beds.items():
        relative = f"beds/{name}.bed" + (".gz" if name in gz else "")
        data = text.encode()
        (directory / relative).write_bytes(gzip.compress(data) if name in gz else data)
        lines.append(f"{name}\t{relative}\n")
    (directory / "strata.tsv").write_text("".join(lines))
    return directory / "strata.tsv"


def cli(mp: pytest.MonkeyPatch, vcfs: Sequence[Path], index: Path, *extra: str) -> Path:
    """Run the entry point and return the output path."""
    output = index.parent / "out.tsv"
    argv = ["stratify-benchmark", "happy", "--vcfs", *map(str, vcfs)]
    argv += ["--stratification", str(index), "--output", str(output), *extra]
    mp.setattr(sys, "argv", argv)
    main()
    return output


def table(path: Path) -> dict[tuple[str, ...], tuple[str, ...]]:
    """Return counts and metrics keyed by stratum, variant type and indel size."""
    with path.open() as handle:
        return {tuple(r[:3]): tuple(r[3:]) for r in csv.reader(handle, delimiter="\t")}


def run(
    mp: pytest.MonkeyPatch,
    tmp: Path,
    records: Sequence[Record],
    beds: dict[str, str],
    *extra: str,
) -> dict[tuple[str, ...], tuple[str, ...]]:
    """Run one sample against the strata and read the table."""
    return table(cli(mp, [vcf(tmp / "s.vcf", records)], strata(tmp, beds), *extra))


def test_metrics_match_hand_calculation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC1, AC2: counts and metrics match hand calculation.

    In chr1:100-300 SNVs have 2 TP, 1 FN, 2 FP: recall 2/3, precision 1/2, F1 4/7.
    N, UNK and MNP calls are skipped. Rows: all calls, strata, outside.
    """
    t = run(
        monkeypatch, tmp_path, BASIC, {"low": "chr1\t100\t300\n", "b": "chr9\t0\t1\n"}
    )
    assert t["low", "SNV", "*"] == ("2", "1", "2", "2", "0.6667", "0.5000", "0.5714")
    assert t["low", "INDEL", "1"] == ("1", "0", "1", "0", "1.0000", "1.0000", "1.0000")
    assert t["outside_all_strata", "SNV", "*"][:4] == ("1", "1", "1", "0")
    assert t["*", "SNV", "*"] == ("3", "2", "3", "2", "0.6000", "0.6000", "0.6000")
    assert [k[0] for k in t][1::6] == ["*", "low", "b", "outside_all_strata"]
    assert [k[1:] for k in t][1:7] == [("SNV", "*"), ("INDEL", "*")] + [
        ("INDEL", b) for b in ("1", "2-25", "26-49", "50+")
    ]


def test_indel_bins_default_configured_and_called_allele(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC3: indel size bins.

    Sizes 1, 2, 25, 26, 49, 50, 60 fill the default bins; multi-allelic records are
    sized by each sample's called ALT; bins come from configuration.
    """
    sizes = [(1, INDEL_TP), (2, INDEL_TP), (25, INDEL_FN), (26, INDEL_FP)]
    sizes += [(49, INDEL_FN), (50, INDEL_TP), (60, INDEL_FP)]
    records: list[Record] = [
        ("chr1", 1000 + 100 * i, "A", "A" + "T" * n, calls)
        for i, (n, calls) in enumerate(sizes)
    ]
    records.append(("chr2", 5, "A", "AT,A" + "T" * 9, ("0/1:FN:INDEL", "0/2:FP:INDEL")))
    t = run(monkeypatch, tmp_path, records, {"x": "chr2\t0\t10\n"})
    assert t["*", "INDEL", "1"][:4] == ("1", "1", "1", "0")
    assert t["*", "INDEL", "2-25"][:4] == ("1", "1", "1", "1")
    assert t["*", "INDEL", "26-49"][:4] == ("0", "1", "0", "1")
    assert t["*", "INDEL", "50+"][:4] == ("1", "0", "1", "1")
    assert t["x", "INDEL", "2-25"][:4] == ("0", "0", "0", "1")
    t = run(
        monkeypatch,
        tmp_path,
        records,
        {"x": "chr1\t0\t5000\n"},
        "--indel-size-bins",
        "1-25",
        "26+",
    )
    assert t["x", "INDEL", "1-25"][:4] == ("2", "1", "2", "0")
    assert t["x", "INDEL", "26+"][:4] == ("1", "1", "1", "2")


def test_multi_sample_counts_are_pooled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC5: pooled recall 2/4 and precision 2/3, not per-sample means."""
    first = vcf(tmp_path / "a.vcf", [("chr1", 101, "A", "G", SNV_TP)])
    second = vcf(
        tmp_path / "b.vcf",
        [
            ("chr1", 101 + i, "A", "G", c)
            for i, c in enumerate([SNV_TP, SNV_FN, SNV_FN, SNV_FP])
        ],
    )
    t = table(
        cli(monkeypatch, [first, second], strata(tmp_path, {"x": "chr1\t0\t999\n"}))
    )
    assert t["x", "SNV", "*"] == ("2", "2", "2", "1", "0.5000", "0.6667", "0.5714")


def test_not_applicable_metrics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC6: no truth or no query gives NA, not 0; F1 is 0 when both metrics are 0."""
    records: list[Record] = [
        ("chr1", 101, "A", "G", SNV_FN),
        ("chr1", 201, "A", "G", SNV_FP),
    ]
    beds = {"t": "chr1\t100\t101\n", "q": "chr1\t200\t201\n", "both": "chr1\t0\t999\n"}
    t = run(monkeypatch, tmp_path, records, beds)
    assert t["t", "SNV", "*"][4:] == ("0.0000", "NA", "NA")
    assert t["q", "SNV", "*"][4:] == ("NA", "0.0000", "NA")
    assert t["q", "INDEL", "*"] == ("0", "0", "0", "0", "NA", "NA", "NA")
    assert t["both", "SNV", "*"][4:] == ("0.0000", "0.0000", "0.0000")


def test_edges_spans_and_overlapping_strata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """AC4, AC8, AC9: coordinates and overlaps.

    BED 100-200 holds POS 101-200; a REF overlapping the region counts; overlapping
    strata count separately; an insertion sits on its padding base; a zero-length
    interval holds no bases.
    """
    records: list[Record] = [
        ("chr1", 100, "A", "G", SNV_FN),
        ("chr1", 101, "A", "G", SNV_TP),
        ("chr1", 200, "A", "G", SNV_TP),
        ("chr1", 201, "A", "G", SNV_FN),
        ("chr1", 97, "ATTTT", "A", INDEL_TP),
        ("chr1", 95, "ATTTT", "A", INDEL_FN),
        ("chr1", 100, "A", "AT", INDEL_FP),
    ]
    t = run(
        monkeypatch,
        tmp_path,
        records,
        {
            "x": "chr1\t100\t200\n",
            "n": "chr1\t150\t160\nchr1\t155\t170\nchr1\t99\t101\n",
            "empty": "chr1\t98\t98\n",
        },
    )
    assert t["x", "SNV", "*"][:4] == ("2", "0", "2", "0")
    assert t["x", "INDEL", "*"][:4] == ("1", "0", "1", "0")
    assert t["n", "SNV", "*"][:4] == ("1", "1", "1", "0")
    assert t["outside_all_strata", "SNV", "*"][:4] == ("0", "1", "0", "0")
    assert t["outside_all_strata", "INDEL", "*"][:4] == ("0", "1", "0", "0")
    assert t["empty", "INDEL", "*"][:4] == ("0", "0", "0", "0")


def test_relative_paths_gzip_inputs_and_comments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """AC4: relative paths, gzip inputs, comments and chromosome naming.

    Paths resolve against the index, gzip BEDs and bgzip VCFs are read, comments are
    skipped and unmatched chromosome names warn.
    """
    beds = {
        "amp": "#h\ntrack x\nchr1\t100\t200\n",
        "non": "chr1\t1000\t1300\n",
        "y": "1\t0\t9\n",
    }
    index = strata(tmp_path / "res", beds, gz=["amp"])
    index.write_text("# comment\n\n" + index.read_text())
    plain = vcf(tmp_path / "s.vcf", BASIC)
    pysam.tabix_compress(str(plain), str(plain) + ".gz")
    monkeypatch.chdir(index.parent / "beds")
    t = table(cli(monkeypatch, [Path(str(plain) + ".gz")], index))
    assert t["amp", "SNV", "*"][:4] == ("2", "1", "2", "2")
    assert t["non", "SNV", "*"][:4] == ("1", "1", "1", "0")
    assert "check naming" in caplog.text


@pytest.mark.parametrize(
    ("index_text", "bed", "source", "bins", "message"),
    [
        ("", "chr1\t0\t9\n", "ok", (), "lists no strata"),
        ("\xff\n", "chr1\t0\t9\n", "ok", (), "Cannot read index"),
        ("x\n", "chr1\t0\t9\n", "ok", (), "expected a stratum name and a BED path"),
        ("x\ty\tz\n", "chr1\t0\t9\n", "ok", (), "expected a stratum name"),
        ("x\tbeds/no.bed\n", "chr1\t0\t9\n", "ok", (), "BED file not found"),
        ("x\tbeds/x.bed\n" * 2, "chr1\t0\t9\n", "ok", (), "'x' is a duplicate"),
        ("*\tbeds/x.bed\n", "chr1\t0\t9\n", "ok", (), "'*' is reserved"),
        (None, "", "ok", (), "index not found"),
        ("x\tbeds/x.bed\n", "chr1 1 2\n", "ok", (), "x.bed:1: malformed BED line"),
        ("x\tbeds/x.bed\n", "chr1\t1\n", "ok", (), "malformed BED line"),
        ("x\tbeds/x.bed\n", " \t1\t2\n", "ok", (), "malformed BED line"),
        (
            "x\tbeds/x.bed\n",
            "chr1\ta\t2\n",
            "ok",
            (),
            "malformed BED coordinates 'a', '2'",
        ),
        ("x\tbeds/x.bed\n", "chr1\t2\t1\n", "ok", (), "malformed BED interval 2-1"),
        ("x\tbeds/x.bed\n", "chr1\t-1\t1\n", "ok", (), "coordinates '-1', '1'"),
        ("x\tbeds/x.bed\n", "chr1\t\xc2\xb2\t5\n", "ok", (), "coordinates '²', '5'"),
        ("x\tbeds/x.bed\n", "\x1f\x8bbad", "ok", (), "Cannot read BED file"),
        ("x\tbeds/x.bed\n", CORRUPT_GZIP, "ok", (), "Cannot read BED file"),
        ("x\tbeds/x.bed\n", "", "csv", (), "Unrecognized hap.py output format"),
        ("x\tbeds/x.bed\n", "", "gzip", (), "Unrecognized hap.py output format"),
        ("x\tbeds/x.bed\n", "", "sample", (), "Unrecognized hap.py output format"),
        ("x\tbeds/x.bed\n", "", "number", (), "declared as Number=1, Type=String"),
        ("x\tbeds/x.bed\n", "", "record", (), "s.vcf: malformed record"),
        ("x\tbeds/x.bed\n", "", "bd", (), "chr1:9 QUERY: unexpected BD 'TYPO'"),
        ("x\tbeds/x.bed\n", "", "bvt", (), "chr1:9 TRUTH: BD TP lacks BVT"),
        ("x\tbeds/x.bed\n", "", "missing", (), "hap.py output not found"),
        ("x\tbeds/x.bed\n", "", "ok", ("1", "3+"), "leave no gaps or overlaps"),
        ("x\tbeds/x.bed\n", "", "ok", ("1-5", "5+"), "leave no gaps or overlaps"),
        ("x\tbeds/x.bed\n", "", "ok", ("2+",), "must start at 1"),
        ("x\tbeds/x.bed\n", "", "ok", ("1", "2-25"), "open-ended, such as 26+"),
        ("x\tbeds/x.bed\n", "", "ok", ("1", "x"), "Invalid indel size bin 'x'"),
        ("x\tbeds/x.bed\n", "", "ok", ("0", "1+"), "Invalid indel size bin '0'"),
        ("x\tbeds/x.bed\n", "", "ok", ("5-2", "6+"), "Invalid indel size bin '5-2'"),
    ],
)
def test_invalid_input_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    index_text: str | None,
    bed: str,
    source: str,
    bins: tuple[str, ...],
    message: str,
) -> None:
    """AC3, AC7: bad indexes, BEDs, hap.py outputs and bins give an error, exit 1."""
    index = strata(tmp_path, {"x": ""})
    (tmp_path / "beds" / "x.bed").write_bytes(bed.encode("latin-1"))
    if index_text is None:
        index.unlink()
    else:
        index.write_bytes(index_text.encode("latin-1"))
    path = vcf(tmp_path / "s.vcf", BASIC)
    if source == "csv":
        path = Path(__file__).parent / "data" / "sample1.happy.raw.summary.csv"
    elif source == "gzip":
        path = tmp_path / "s.vcf.gz"
        path.write_bytes(gzip.compress((tmp_path / "s.vcf").read_bytes()))
    elif source == "sample":
        path = vcf(tmp_path / "s.vcf", [], COLUMNS.replace("TRUTH\tQUERY", "S"))
    elif source == "number":
        path.write_text(path.read_text().replace("ID=BVT,Number=1", "ID=BVT,Number=."))
    elif source == "record":
        with path.open("a") as handle:
            handle.write("chr1\tx\t.\tA\tG\t.\tPASS\t.\tGT:BD:BVT\t0/1:TP:SNP\n")
    elif source == "bd":
        path = vcf(path, [*BASIC, ("chr1", 9, "A", "G", (NO, "0/1:TYPO:SNP"))])
    elif source == "bvt":
        path = vcf(path, [*BASIC, ("chr1", 9, "A", "G", ("0/1:TP:.", NO))])
    elif source == "missing":
        path = tmp_path / "none.vcf"
    extra = ["--indel-size-bins", *bins] if bins else []
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit) as exit_info:
        cli(monkeypatch, [path], index, *extra)
    assert exit_info.value.code == 1
    assert message in caplog.text
    assert not (tmp_path / "out.tsv").exists()


@pytest.mark.parametrize(
    ("engine", "extra", "message"),
    [
        ("truvari", [], "invalid choice"),
        ("HAPPY", [], "invalid choice"),
        ("", [], "invalid choice"),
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
    argv = ["stratify-benchmark", engine, "--vcfs", "a", "--stratification", "b"]
    monkeypatch.setattr(sys, "argv", [*argv, "--output", "c", *extra])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
