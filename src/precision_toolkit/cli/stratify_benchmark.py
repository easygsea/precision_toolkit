"""Pool hap.py per-stratum counts across samples and report recall, precision and F1.

Usage:
    stratify-benchmark happy --inputs <sample.extended.csv> [...]
    --output <stratified_metrics.tsv> [--decimals <decimals>]
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from precision_toolkit.core.constants import DEFAULT_DECIMALS
from precision_toolkit.core.format import format_percentage
from precision_toolkit.core.logging_setup import setup_logging

KEYS = ["Subset", "Type", "Subtype", "Filter"]
COUNTS = ["TRUTH.TP", "TRUTH.FN", "QUERY.TP", "QUERY.FP", "QUERY.UNK"]
METRICS = ["Recall", "Precision", "F1"]


def read_extended(path: Path) -> pd.DataFrame:
    """Return the Genotype * and QQ * counts of a hap.py extended.csv."""
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read hap.py output {path}: {error}") from error
    missing = [c for c in [*KEYS, "Genotype", "QQ", *COUNTS] if c not in table]
    if missing:
        raise ValueError(
            f"Unrecognized hap.py output {path}: missing {', '.join(missing)}"
        )
    table = table[(table["Genotype"] == "*") & (table["QQ"] == "*")]
    counts = table[COUNTS].apply(pd.to_numeric, errors="coerce")
    valid = (counts >= 0) & (counts < float("inf")) & (counts == counts.round())
    if table.empty or not valid.all(axis=None):
        raise ValueError(f"hap.py output {path} needs Genotype * rows of integers >= 0")
    return pd.concat([table[KEYS], counts.astype("int64")], axis=1)


def pool(paths: Sequence[Path]) -> pd.DataFrame:
    """Sum counts per stratum, type, subtype and filter; NaN marks undefined metrics."""
    tables = pd.concat([read_extended(path) for path in paths])
    pooled = tables.groupby(KEYS, sort=False, as_index=False)[COUNTS].sum()
    recall = pooled["TRUTH.TP"] / (pooled["TRUTH.TP"] + pooled["TRUTH.FN"])
    precision = pooled["QUERY.TP"] / (pooled["QUERY.TP"] + pooled["QUERY.FP"])
    f1 = 2 * precision * recall / (precision + recall)
    f1 = f1.mask((precision == 0) & (recall == 0), 0.0)
    return pooled.assign(Recall=recall, Precision=precision, F1=f1)


def main() -> None:
    """Write the pooled per-stratum metrics table, exiting 1 on invalid input."""
    parser = argparse.ArgumentParser(
        prog="stratify-benchmark",
        description="Pool per-stratum TP, FP and FN across samples and report recall, "
        "precision and F1. Informational use only.",
    )
    parser.add_argument("engine", choices=["happy"])
    parser.add_argument("--inputs", nargs="+", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="Output TSV")
    parser.add_argument(
        "--decimals",
        type=int,
        default=DEFAULT_DECIMALS,
        help=f"Decimal places for metric percentages (default: {DEFAULT_DECIMALS}).",
    )
    args = parser.parse_args()
    if args.decimals < 0:
        parser.error(f"--decimals must be >= 0, not {args.decimals}")
    setup_logging()
    try:
        table = pool(args.inputs)
    except ValueError as error:
        logging.getLogger(__name__).error(str(error))
        sys.exit(1)
    for column in METRICS:
        table[column] = table[column].map(
            lambda x: "NA" if pd.isna(x) else format_percentage(x, args.decimals)
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.output, sep="\t", index=False)


if __name__ == "__main__":
    main()
