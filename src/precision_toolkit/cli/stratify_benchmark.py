"""Report pooled variant benchmarking metrics per genomic stratum.

Usage:
    stratify-benchmark <engine> --vcfs <sample.vcf.gz> [<sample.vcf.gz> ...]
    --stratification <index.tsv> --output <stratified_metrics.tsv>
    [--indel-size-bins <bin> ...] [--decimals <decimals>]

Example:
    stratify-benchmark happy --vcfs A.raw.vcf.gz B.raw.vcf.gz
    --stratification GRCh38-all-stratifications.tsv --output stratified.tsv
"""

import argparse
import logging
import sys
from pathlib import Path

from precision_toolkit.analysis import stratification as strat
from precision_toolkit.core.logging_setup import setup_logging


def main() -> None:
    """Write the per-stratum metrics table, exiting 1 on invalid input."""
    parser = argparse.ArgumentParser(
        prog="stratify-benchmark",
        description="Report pooled TP, FP, FN, recall, precision and F1 per genomic "
        "stratum for SNVs and indel size bins. Informational use only.",
    )
    parser.add_argument("engine", choices=[e.value for e in strat.StratificationEngine])
    parser.add_argument(
        "--vcfs", nargs="+", required=True, type=Path, help="Per-variant VCFs to pool"
    )
    parser.add_argument(
        "--stratification",
        required=True,
        type=Path,
        help="TSV of stratum name and BED path, relative to the index",
    )
    parser.add_argument("--output", required=True, type=Path, help="Output TSV")
    parser.add_argument(
        "--indel-size-bins",
        nargs="+",
        default=list(strat.DEFAULT_INDEL_BINS),
        help=f"Indel bins in bp (default: {' '.join(strat.DEFAULT_INDEL_BINS)})",
    )
    parser.add_argument("--decimals", type=int, default=4, help="(default: 4)")
    args = parser.parse_args()
    if args.decimals < 0:
        parser.error(f"--decimals must be >= 0, not {args.decimals}")
    setup_logging()
    try:
        bins = strat.parse_size_bins(args.indel_size_bins)
        strata = strat.read_stratification_index(args.stratification)
        engine = strat.StratificationEngine(args.engine)
        rows = strat.stratify(engine, args.vcfs, strata, bins)
    except strat.StratificationError as error:
        logging.getLogger(__name__).error(str(error))
        sys.exit(1)
    strat.write_table(rows, args.output, args.decimals)


if __name__ == "__main__":
    main()
