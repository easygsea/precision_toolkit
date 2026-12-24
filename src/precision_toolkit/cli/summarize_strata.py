"""Write an Excel report of hap.py stratified metrics per sample and pooled.

Usage:
    summarize-strata <sample.extended.csv> [...] --output <report.xlsx>
    [--label <label>] [--min-truth <n>]

The Metrics sheet lists recall, precision and F1 per sample and, for two or more
samples, pooled as "combined". The Charts sheet plots recall and precision loss (100%
minus the metric) by stratum for SNPs and indels, and by indel size.
"""

import argparse
import logging
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from precision_toolkit.core.logging_setup import setup_logging

KEYS = ["Type", "Subtype", "Subset", "Filter"]
COUNTS = ["TRUTH.TOTAL", "TRUTH.TP", "TRUTH.FN", "QUERY.TOTAL", "QUERY.TP", "QUERY.FP"]
METRICS = ["Recall", "Precision", "F1"]
COMBINED = "combined"
SIZE_BIN = re.compile(r"([DIC])(\d+)_(\d+|PLUS)")
SIZE_KIND = {"D": "Del", "I": "Ins", "C": "Complex"}
COUNT_LABELS = ("Truth variants", "Missed (FN)", "False (FP)")
BOLD = Font(bold=True)


def sample_name(path: Path, label: str | None) -> str:
    """Return the file name without ``.extended.csv[.gz]`` and ``.<label>``."""
    name = re.sub(r"\.extended\.csv(\.gz)?$", "", path.name)
    return name.removesuffix(f".{label}") if label else name


def read_extended(path: Path) -> pd.DataFrame:
    """Return the Genotype * and QQ * counts of a hap.py extended.csv."""
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read hap.py output {path}: {error}") from error
    missing = [c for c in [*KEYS, "Genotype", "QQ", *COUNTS] if c not in table]
    if missing:
        raise ValueError(f"{path} is missing {', '.join(missing)}; use extended.csv")
    table = table[(table["Genotype"] == "*") & (table["QQ"] == "*")]
    counts = table[COUNTS].apply(pd.to_numeric, errors="coerce")
    valid = (counts >= 0) & (counts < float("inf")) & (counts == counts.round())
    if table.empty or not valid.all(axis=None):
        raise ValueError(f"{path} needs Genotype * rows of integer counts >= 0")
    return pd.concat([table[KEYS], counts.astype("int64")], axis=1)


def metrics_table(paths: Sequence[Path], label: str | None) -> pd.DataFrame:
    """Return counts and metrics per sample, then pooled across samples."""
    frames = {}
    for path in paths:
        name = sample_name(path, label)
        if name in frames or (name == COMBINED and len(paths) > 1):
            raise ValueError(f"Sample name '{name}' of {path} is not unique")
        frames[name] = read_extended(path).assign(Sample=name)
    if len(frames) > 1:
        pooled = pd.concat(frames.values()).groupby(KEYS, sort=False)[COUNTS].sum()
        frames[COMBINED] = pooled.reset_index().assign(Sample=COMBINED)
    table = pd.concat(frames.values(), ignore_index=True)
    recall = table["TRUTH.TP"] / (table["TRUTH.TP"] + table["TRUTH.FN"])
    precision = table["QUERY.TP"] / (table["QUERY.TP"] + table["QUERY.FP"])
    f1 = 2 * recall * precision / (recall + precision)
    table = table.assign(Recall=recall, Precision=precision, F1=f1)
    return table[["Sample", *KEYS, *COUNTS, *METRICS]]


def chart_groups(table: pd.DataFrame, min_truth: int) -> list[tuple[str, pd.DataFrame]]:
    """Return chart titles with Label-indexed pooled rows, PASS where available."""
    pool = table[table["Sample"] == table["Sample"].iloc[-1]]
    filt = "PASS" if (pool["Filter"] == "PASS").any() else "ALL"
    pool = pool[(pool["Filter"] == filt) & (pool["TRUTH.TOTAL"] >= min_truth)]
    groups = []
    for kind in ("SNP", "INDEL"):
        rows = pool[(pool["Type"] == kind) & (pool["Subtype"] == "*")]
        labels = rows["Subset"].replace("*", "Whole genome")
        groups.append((f"{kind} by stratum, {filt}", rows.set_axis(labels)))
    bins = pool[(pool["Type"] == "INDEL") & (pool["Subset"] == "*")]
    sizes = {}
    for subtype in bins["Subtype"]:
        if match := SIZE_BIN.fullmatch(subtype):
            kind, low, high = match.groups()
            span = "+" if high == "PLUS" else f"-{high}"
            order = (list(SIZE_KIND).index(kind), int(low))
            sizes[subtype] = (order, f"{SIZE_KIND[kind]} {low}{span} bp")
    subtypes = enumerate(bins["Subtype"])
    order = sorted((sizes[s][0], i) for i, s in subtypes if s in sizes)
    bins = bins.iloc[[i for _, i in order]]
    labels = [sizes[subtype][1] for subtype in bins["Subtype"]]
    groups.append((f"INDEL by size, whole genome, {filt}", bins.set_axis(labels)))
    return [(title, rows) for title, rows in groups if not rows.empty]


def write_sheet(sheet: Worksheet, frame: pd.DataFrame, row: int = 1) -> None:
    """Write ``frame`` with a bold header at ``row``; NaN becomes an empty cell."""
    for col, name in enumerate(frame.columns, start=1):
        sheet.cell(row, col, name).font = BOLD
    for r, values in enumerate(frame.itertuples(index=False), start=row + 1):
        for col, value in enumerate(values, start=1):
            cell = sheet.cell(r, col, None if pd.isna(value) else value)
            name = frame.columns[col - 1]
            if name in COUNTS or name in COUNT_LABELS:
                cell.number_format = "#,##0"
            elif name in METRICS or name.endswith("loss"):
                cell.number_format = "0.00%"


def style_chart(chart: BarChart) -> None:
    """Put the legend below, groups top to bottom and loss from 0% on shown axes.

    Attributes are set through ``Any`` because openpyxl's descriptors confuse ty.
    """
    styled: Any = chart
    styled.legend.position = "b"
    styled.x_axis.scaling.orientation = "maxMin"
    styled.y_axis.scaling.min = 0
    styled.y_axis.number_format = "0.00%"
    styled.x_axis.delete = styled.y_axis.delete = False


def write_report(table: pd.DataFrame, output: Path, min_truth: int) -> int:
    """Write the Charts and Metrics sheets and return the number of charts."""
    book = Workbook()
    charts = book.active
    charts.title = "Charts"
    pooled = table["Sample"].iloc[-1]
    charts["A1"] = (
        f"Loss is 100% minus recall or precision; lower is better. Charts show "
        f"{pooled} rows with at least {min_truth:,} truth variants; see Metrics for "
        "each sample. Strata can overlap."
    )
    row = 3
    groups = chart_groups(table, min_truth)
    for title, rows in groups:
        data = pd.DataFrame(
            {
                title: rows.index,
                "Truth variants": rows["TRUTH.TOTAL"].to_numpy(),
                "Missed (FN)": rows["TRUTH.FN"].to_numpy(),
                "False (FP)": rows["QUERY.FP"].to_numpy(),
                "Recall loss": 1 - rows["Recall"].to_numpy(),
                "Precision loss": 1 - rows["Precision"].to_numpy(),
            }
        )
        write_sheet(charts, data, row)
        chart = BarChart()
        chart.type, chart.title = "bar", title
        last = row + len(data)
        chart.add_data(
            Reference(charts, min_col=5, max_col=6, min_row=row, max_row=last),
            titles_from_data=True,
        )
        labels = Reference(charts, min_col=1, min_row=row + 1, max_row=last)
        chart.set_categories(labels)
        style_chart(chart)
        chart.width, chart.height = 18, max(7.5, 3 + 0.7 * len(data))
        charts.add_chart(chart, f"H{row}")
        row += max(len(data) + 3, int(chart.height / 0.53) + 2)
    charts.column_dimensions["A"].width = 40
    metrics = book.create_sheet("Metrics")
    write_sheet(metrics, table)
    metrics.freeze_panes = "F2"
    metrics.auto_filter.ref = metrics.dimensions
    output.parent.mkdir(parents=True, exist_ok=True)
    book.save(output)
    return len(groups)


def main() -> None:
    """Write the report, exiting 1 on invalid input."""
    parser = argparse.ArgumentParser(
        prog="summarize-strata",
        description="Write an Excel report of hap.py extended.csv metrics per sample "
        "and pooled across samples, with loss charts. Informational use only.",
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="hap.py extended.csv")
    parser.add_argument("--output", required=True, type=Path, help="Output .xlsx")
    parser.add_argument(
        "--label", help="Drop .<label> from sample names, e.g. raw or curated"
    )
    parser.add_argument(
        "--min-truth",
        type=int,
        default=100,
        help="Chart only rows with this many truth variants (default: 100)",
    )
    args = parser.parse_args()
    if args.min_truth < 0:
        parser.error(f"--min-truth must be >= 0, not {args.min_truth}")
    setup_logging()
    try:
        table = metrics_table(args.inputs, args.label)
    except ValueError as error:
        logging.getLogger(__name__).error(str(error))
        sys.exit(1)
    charts = write_report(table, args.output, args.min_truth)
    logging.getLogger(__name__).info("Wrote %s with %d charts", args.output, charts)


if __name__ == "__main__":
    main()
