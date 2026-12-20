"""Stratify variant benchmarking results by genomic regions.

An engine collector turns per-variant output into truth TP and FN and query TP and FP
calls; stratification, pooling and metrics are shared. Only hap.py is supported: its
annotated VCF (``--write-vcf``) has ``TRUTH`` and ``QUERY`` columns with the decision
in ``FORMAT/BD`` and the variant type in ``FORMAT/BVT``.

BED intervals are 0-based and half-open. A record occupies ``[POS - 1, POS - 1 +
len(REF))`` and counts for a stratum when this overlaps any of its intervals, so a
variant spanning a region boundary counts for the region.
"""

import gzip
import logging
import math
import re
import zlib
from array import array
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path

import numpy as np
import pysam

logger = logging.getLogger(__name__)

ALL_STRATUM, OUTSIDE_STRATUM = "*", "outside_all_strata"
DEFAULT_INDEL_BINS = ("1", "2-25", "26-49", "50+")
COLUMNS = ("Stratum", "Variant Type", "Indel Size", "TRUTH.TP", "TRUTH.FN")
COLUMNS += ("QUERY.TP", "QUERY.FP", "Recall", "Precision", "F1")
OUTCOMES = 4
DECISIONS = {"TRUTH": {"TP": 0, "FN": 1}, "QUERY": {"TP": 2, "FP": 3}}
MISSING = {None, "."}
UNCOUNTED_DECISIONS = {*MISSING, "N", "UNK"}
BED_COLUMNS, INDEX_COLUMNS = 3, 2

SizeBin = tuple[str, int, float]
Calls = tuple[list[str], np.ndarray, np.ndarray, np.ndarray]


class StratificationError(ValueError):
    """Invalid stratification, BED, bin or benchmarking input."""


class StratificationEngine(StrEnum):
    """Benchmarking engines whose per-variant output can be stratified."""

    HAPPY = "happy"


def parse_size_bins(specs: Sequence[str]) -> list[SizeBin]:
    """Parse contiguous indel size bins such as ``1 2-25 26-49 50+``."""
    bins: list[SizeBin] = []
    expected: float = 1
    for spec in specs:
        match = re.fullmatch(r"(\d+)(?:-(\d+)|(\+))?", spec)
        if not match or int(match[1]) < 1 or int(match[2] or match[1]) < int(match[1]):
            raise StratificationError(
                f"Invalid indel size bin {spec!r}: use N, N-M or N+"
            )
        if int(match[1]) != expected:
            raise StratificationError(
                "Indel size bins must start at 1, be in ascending order and leave no "
                f"gaps or overlaps; check {spec!r}"
            )
        upper = math.inf if match[3] else int(match[2] or match[1])
        bins.append((spec, int(match[1]), upper))
        expected = upper + 1
    if expected != math.inf:
        raise StratificationError(
            f"The last indel size bin must be open-ended, such as {expected}+"
        )
    return bins


def read_stratification_index(index: Path) -> list[tuple[str, Path]]:
    """Read stratum names and BED paths, relative to the index, from a TSV index."""
    if not index.is_file():
        raise StratificationError(f"Stratification index not found: {index}")
    try:
        lines = index.read_text().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise StratificationError(f"Cannot read index {index}: {error}") from error
    strata: dict[str, Path] = {}
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        columns = [column.strip() for column in line.split("\t")]
        where = f"{index}:{number}"
        if len(columns) != INDEX_COLUMNS or not all(columns):
            raise StratificationError(
                f"{where}: expected a stratum name and a BED path separated by one tab"
            )
        name, bed = columns
        if name in (ALL_STRATUM, OUTSIDE_STRATUM) or name in strata:
            problem = "is a duplicate" if name in strata else "is reserved"
            raise StratificationError(f"{where}: stratum name {name!r} {problem}")
        strata[name] = index.parent / bed
        if not strata[name].is_file():
            raise StratificationError(f"{where}: BED file not found: {strata[name]}")
    if not strata:
        raise StratificationError(f"Stratification index lists no strata: {index}")
    return list(strata.items())


def read_bed(path: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Read a plain or gzip BED file into sorted, merged intervals per chromosome."""
    intervals: dict[str, list[tuple[int, int]]] = {}
    try:
        with path.open("rb") as handle:
            opener = gzip.open if handle.read(2) == b"\x1f\x8b" else open
        with opener(path, "rt") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip() or line.startswith(("#", "track", "browser")):
                    continue
                columns = line.rstrip("\r\n").split("\t")
                where = f"{path}:{number}"
                if len(columns) < BED_COLUMNS or not columns[0].strip():
                    raise StratificationError(
                        f"{where}: malformed BED line; expected a chromosome, start "
                        "and end separated by tabs"
                    )
                if not (columns[1].isdecimal() and columns[2].isdecimal()):
                    raise StratificationError(
                        f"{where}: malformed BED coordinates "
                        f"{columns[1]!r}, {columns[2]!r}; expected integers >= 0"
                    )
                start, end = int(columns[1]), int(columns[2])
                if end < start:
                    raise StratificationError(
                        f"{where}: malformed BED interval {start}-{end}; end < start"
                    )
                if end > start:
                    intervals.setdefault(columns[0], []).append((start, end))
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as error:
        raise StratificationError(f"Cannot read BED file {path}: {error}") from error
    merged = {}
    for chrom, pairs in intervals.items():
        array = np.array(sorted(pairs), dtype=np.int64)
        ends = np.maximum.accumulate(array[:, 1])
        first = np.r_[True, array[1:, 0] > ends[:-1]]
        last = np.r_[np.flatnonzero(first)[1:] - 1, len(array) - 1]
        merged[chrom] = (array[first, 0], ends[last])
    return merged


def _category(
    record: pysam.VariantRecord, call: pysam.VariantRecordSample, bins: list[SizeBin]
) -> int | None:
    """Return 0 for an SNV, 1 + bin index for an indel, or None for other types."""
    if call.get("BVT") == "SNP":
        return 0
    if call.get("BVT") != "INDEL":
        return None
    alleles = record.alleles or ()
    called = [alleles[i] for i in call.get("GT") or () if i and i < len(alleles)]
    ref = record.ref or ""
    size = max([abs(len(alt) - len(ref)) for alt in called or record.alts or ()] + [1])
    return 1 + next(i for i, (_, low, high) in enumerate(bins) if low <= size <= high)


def collect_happy_calls(paths: Sequence[Path], bins: list[SizeBin]) -> Calls:
    """Return chromosomes, spans and category-outcome codes from hap.py VCFs."""
    chroms: list[str] = []
    starts, ends, codes = array("q"), array("q"), array("q")
    for path in paths:
        if not path.is_file():
            raise StratificationError(f"hap.py output not found: {path}")
        unrecognized = f"Unrecognized hap.py output format: {path}"
        try:
            vcf = pysam.VariantFile(str(path))
        except (OSError, ValueError, NotImplementedError) as error:
            raise StratificationError(f"{unrecognized}: {error}") from error
        with vcf:
            formats = vcf.header.formats
            if not (
                {"TRUTH", "QUERY"} <= set(vcf.header.samples)
                and all(
                    key in formats
                    and formats[key].number == 1
                    and formats[key].type == "String"
                    for key in ("BD", "BVT")
                )
            ):
                raise StratificationError(
                    f"{unrecognized}. Expected an annotated VCF from hap.py "
                    "--write-vcf with TRUTH and QUERY samples and FORMAT BD and BVT "
                    "declared as Number=1, Type=String"
                )
            try:
                for record in vcf:
                    for sample, decisions in DECISIONS.items():
                        call = record.samples[sample]
                        where = f"{path}: {record.chrom}:{record.pos} {sample}"
                        decision = call.get("BD")
                        if decision in UNCOUNTED_DECISIONS:
                            continue
                        if decision not in decisions:
                            raise StratificationError(
                                f"{where}: unexpected BD {decision!r}"
                            )
                        if call.get("BVT") in MISSING:
                            raise StratificationError(
                                f"{where}: BD {decision} lacks BVT"
                            )
                        outcome = decisions[decision]
                        category = _category(record, call, bins)
                        if category is not None:
                            chroms.append(record.chrom)
                            starts.append(record.pos - 1)
                            ends.append(record.pos - 1 + max(len(record.ref or ""), 1))
                            codes.append(category * OUTCOMES + outcome)
            except StratificationError:
                raise
            except (OSError, ValueError) as error:
                raise StratificationError(
                    f"Cannot read hap.py output {path}: malformed record ({error})"
                ) from error
    as_numpy = [
        np.frombuffer(values, dtype=np.int64) for values in (starts, ends, codes)
    ]
    return chroms, as_numpy[0], as_numpy[1], as_numpy[2]


COLLECTORS = {StratificationEngine.HAPPY: collect_happy_calls}


def compute_metrics(
    truth_tp: int, truth_fn: int, query_tp: int, query_fp: int
) -> tuple[float, float, float]:
    """Return recall, precision and F1 as in hap.py.

    Recall or precision is NaN (not applicable) when it has no truth or query calls,
    and F1 is NaN when either is. F1 is 0 when both are 0, as in ``F1ScoreMetrics``.
    """
    recall = truth_tp / (truth_tp + truth_fn) if truth_tp + truth_fn else math.nan
    precision = query_tp / (query_tp + query_fp) if query_tp + query_fp else math.nan
    total = precision + recall
    return recall, precision, 2 * precision * recall / total if total else 0.0


def stratify(
    engine: StratificationEngine,
    paths: Sequence[Path],
    strata: Sequence[tuple[str, Path]],
    bins: list[SizeBin],
) -> list[list[object]]:
    """Return pooled rows for all calls, each stratum, then calls outside strata."""
    chroms, starts, ends, codes = COLLECTORS[engine](paths, bins)
    logger.info(f"Collected {len(codes)} TP, FP and FN calls")
    chrom_array = np.array(chroms, dtype=object)
    spans = {}
    for chrom in dict.fromkeys(chroms):
        calls = np.flatnonzero(chrom_array == chrom)
        unique, inverse = np.unique(
            np.stack([starts[calls], ends[calls]], axis=1), axis=0, return_inverse=True
        )
        spans[chrom] = (calls, unique, inverse.reshape(-1))

    def rows(name: str, mask: np.ndarray) -> list[list[object]]:
        counts = np.bincount(codes[mask], minlength=(1 + len(bins)) * OUTCOMES)
        counts = counts.reshape(-1, OUTCOMES)
        groups = [("SNV", "*", counts[0]), ("INDEL", "*", counts[1:].sum(axis=0))]
        groups += [("INDEL", b[0], counts[1 + i]) for i, b in enumerate(bins)]
        return [
            [name, kind, size, *map(int, values), *compute_metrics(*map(int, values))]
            for kind, size, values in groups
        ]

    table = rows(ALL_STRATUM, np.ones(len(codes), dtype=bool))
    inside = np.zeros(len(codes), dtype=bool)
    for name, bed in strata:
        regions = read_bed(bed)
        if spans and not regions.keys() & spans.keys():
            logger.warning(f"Stratum {name}: no chromosome matches; check naming")
        mask = np.zeros(len(codes), dtype=bool)
        for chrom, (calls, unique, inverse) in spans.items():
            if chrom in regions:
                region_starts, region_ends = regions[chrom]
                last = np.searchsorted(region_starts, unique[:, 1]) - 1
                hits = (last >= 0) & (region_ends[last.clip(0)] > unique[:, 0])
                mask[calls] = hits[inverse]
        inside |= mask
        table += rows(name, mask)
    return table + rows(OUTSIDE_STRATUM, ~inside)


def write_table(rows: list[list[object]], output: Path, decimals: int) -> None:
    """Write rows as a TSV; NaN metrics become ``NA``."""

    def cell(value: object) -> str:
        if not isinstance(value, float):
            return str(value)
        return "NA" if math.isnan(value) else f"{value:.{decimals}f}"

    output.parent.mkdir(parents=True, exist_ok=True)
    lines = ["\t".join(COLUMNS)] + ["\t".join(map(cell, row)) for row in rows]
    output.write_text("\n".join(lines) + "\n")
