"""Write an Excel report of hap.py stratified metrics.

Usage:
    summarise-strata <sample.extended.csv> [...] [--output <report.xlsx>]
    [--label <label>] [--min-truth <n>] [--title <title>] [--config <json>]
    summarise-strata <sample.extended.csv> [...] --list-subsets
    summarise-strata --write-config <json>
"""

import argparse
import csv
import gzip
import json
import logging
import math
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import Cell
from openpyxl.chart import BarChart, LineChart, Reference, Series
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties as Shape
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing import text as draw
from openpyxl.drawing.line import LineProperties as Line
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col_letter
from openpyxl.utils.indexed_list import IndexedList
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.worksheet import Worksheet

from precision_toolkit.core.logging_setup import setup_logging

LOGGER = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "regions": [
        ["Outside all difficult regions", "notinalldifficultregions"],
        ["Tandem repeats and homopolymers", "AllTandemRepeatsandHomopolymers_slop5"],
        ["Low mappability (all)", "lowmappabilityall"],
        ["Segmental duplications", "segdups"],
        ["VDJ", "VDJ"],
        ["MHC", "MHC"],
        ["LINE-1 over 500 bp", "L1H_gt500"],
    ],
    "error_contexts": [
        ["Low mappability and segdups", "alllowmapandsegdupregions"],
        ["Tandem repeats and homopolymers", "AllTandemRepeatsandHomopolymers_slop5"],
        ["Outside all difficult regions", "notinalldifficultregions"],
    ],
    "homopolymers": [
        ["4-6 bp", "SimpleRepeat_homopolymer_4to6_slop5"],
        ["7-11 bp", "SimpleRepeat_homopolymer_7to11_slop5"],
        ["12+ bp", "SimpleRepeat_homopolymer_ge12_slop5"],
        ["21+ bp (subset of 12+)", "SimpleRepeat_homopolymer_ge21_slop5"],
    ],
    "gc_pattern": r"gc(\d+)(?:to(\d+))?_slop50",
}

KEYS = ["Type", "Subtype", "Subset", "Filter"]
RATES = ["METRIC.Recall", "METRIC.Precision", "METRIC.F1_Score"]
RECALL, PRECISION, F1 = RATES
RATIOS = [*RATES, "METRIC.Frac_NA"]
COUNTS = ["TRUTH.TOTAL", "TRUTH.TP", "TRUTH.FN", "QUERY.TOTAL", "QUERY.TP", "QUERY.FP"]
COUNTS += ["QUERY.UNK", "FP.gt", "FP.al"]
CHART_COUNTS = ["TRUTH.TOTAL", "TRUTH.FN", "QUERY.FP"]
TABLE_COUNTS = ["TRUTH.TP", "TRUTH.FN", "QUERY.FP"]
ID_COLUMNS = {*KEYS, "Genotype", "QQ.Field", "QQ"}
COMBINED = "combined"
RESERVED = {COMBINED, "charts", "chart data"}
SIZE_BIN = re.compile(r"([DI])(\d+)_(\d+|PLUS)")
BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")
SHEET_NAME_LIMIT, PAIR, HIGH_GC, MIN_GC_BINS = 31, 2, 50, 3
MAX_LABELLED_BARS, MAX_PRECISE_BARS, FEW_BARS, WRAP_NOTE = 16, 12, 6, 230
METRIC_TOLERANCE, SMALL_LOSS, FINE_STEP = 1e-4, 0.001, 0.0001

SAMPLE_COLORS = ["257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17"]
SAMPLE_COLORS += ["6A4CE2", "A0522D", "00A3B4", "C0392B"]
TYPE_COLORS = {"SNP": "00B894", "INDEL": "6A4CE2"}
FONT, SIZE, ROW_HEIGHT, CHART_HEIGHT = "Aptos Narrow", 12, 16, 11.5
GREY, DARK, MUTED = "E7E7E7", "191919", "666666"
THIN = Side(style="thin", color="C2C2C2")
LOSS, COUNT = "0.000%", "#,##0"
SHORT_LOSS = {RECALL: "Recall loss", PRECISION: "Precision loss", F1: "F1 loss"}
PANELS = (("B", "recall", RECALL), ("K", "precision", PRECISION), ("T", "F1", F1))
HIDDEN_LABEL_PARTS = dict.fromkeys(
    ("showSerName", "showCatName", "showLegendKey", "showPercent"), False
)
POOLED_NOTE = 1
NOTES = [
    " ".join(note.split())
    for note in """
Loss = 100% - metric. TP = true positive (TRUTH.TP); FN = false negative (TRUTH.FN);
FP = false positive (QUERY.FP).

Combined recall = summed TRUTH.TP / summed TRUTH.TOTAL.
Combined precision = summed QUERY.TP / (summed QUERY.TP + QUERY.FP).

Recall, precision and F1 share a chart scale within each row, except the first.

Recall is N/A without truth variants; precision is N/A without scored calls.
hap.py often reports 0 instead.

Regions can overlap, so do not add counts.
Indel bins may exceed the overall INDEL count.

The combined tab pulls rows from sample tabs. Filtering is fine; do not sort.

Chart scales and displayed groups are fixed at generation. Adjust as needed.
""".strip().split("\n\n")
]

Key = tuple[str, str, str, str]
Item = tuple[str, Key]
ChartSeries = list[tuple[int, str, str]]


def to_value(text: str) -> int | float | str | None:
    """Turn numeric text into a number; leave '.', '*' and names alone."""
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    try:
        number = float(text)
    except ValueError:
        return text or None
    return number if math.isfinite(number) else None


def norm_subset(name: object) -> str:
    """Return a region name without a reference prefix or a .bed.gz suffix."""
    name = re.sub(r"\.bed(\.gz)?$", "", str(name))
    return re.sub(r"^(GRCh3[78]|hg19|hg38|CHM13(v?[\d.]+)?)_", "", name)


def sample_name(path: Path, label: str | None) -> str:
    """Return the file name without ``.extended.csv[.gz]`` and ``.<label>``."""
    name = re.sub(r"\.extended\.csv(\.gz)?$", "", path.name)
    return name.removesuffix(f".{label}") if label else name


class Sample:
    """One hap.py extended.csv: raw rows plus Genotype * and QQ * counts."""

    def __init__(self, name: str, path: Path, sheet: str | None = None) -> None:
        """Read ``path``, raising ValueError on unusable input."""
        self.name, self.path, self.sheet = name, path, sheet or name
        opener = gzip.open if path.name.endswith(".gz") else open
        try:
            with opener(path, "rt", newline="", encoding="utf-8-sig") as handle:
                lines = [row for row in csv.reader(handle) if row]
        except (OSError, UnicodeDecodeError, csv.Error) as error:
            raise ValueError(f"Cannot read hap.py output {path}: {error}") from error
        if not lines:
            raise ValueError(f"{path} is empty")
        self.header = head = lines[0]
        if missing := [c for c in KEYS + RATIOS + COUNTS if c not in head]:
            raise ValueError(
                f"{path} is missing {', '.join(missing)}; use hap.py's extended.csv"
            )
        ids = {i for i, h in enumerate(head) if h in ID_COLUMNS}
        self.rows: list[list[Any]] = [
            [v if i in ids else to_value(v) for i, v in enumerate(line)]
            + [None] * (len(head) - len(line))
            for line in lines[1:]
        ]
        self.col = {h: col_letter(i + 1) for i, h in enumerate(head)}
        self.index: dict[Key, int] = {}
        self.data: dict[Key, dict[str, Any]] = {}
        at = {h: i for i, h in enumerate(head)}
        split = [at[c] for c in ("Genotype", "QQ") if c in at]
        for number, row in enumerate(self.rows, start=2):
            if any(row[i] not in ("*", "", None) for i in split):
                continue
            kind, subtype, subset, filt = (str(row[at[k]]) for k in KEYS)
            key = (kind, subtype, subset, filt)
            if key in self.index:
                raise ValueError(f"{path} repeats stratum {', '.join(key)}")
            self.index[key] = number
            self.data[key] = record = {c: row[at[c]] for c in RATIOS + COUNTS}
            for column in COUNTS:
                value = record[column]
                if value in (None, "."):
                    value = 0
                elif isinstance(value, float) and value.is_integer():
                    value = int(value)
                if not isinstance(value, int) or value < 0:
                    raise ValueError(
                        f"{path} row {number}: {column} needs integer counts >= 0, "
                        f"not {value!r}"
                    )
                row[at[column]] = record[column] = value
        if not self.index:
            raise ValueError(f"{path} has no rows with Genotype * and QQ *")
        data = self.data.values()
        checks = [(d[RECALL], d["TRUTH.TP"], d["TRUTH.TOTAL"]) for d in data]
        checks += [
            (d[PRECISION], d["QUERY.TP"], d["QUERY.TP"] + d["QUERY.FP"]) for d in data
        ]
        if bad := sum(
            abs(top / bottom - value) > METRIC_TOLERANCE
            for value, top, bottom in checks
            if bottom and isinstance(value, (int, float))
        ):
            LOGGER.warning(
                "%s: %d recall or precision values do not match their counts", name, bad
            )


def sheet_name(name: str, taken: set[str]) -> str:
    """Return ``name`` as a valid Excel sheet name not in ``taken`` (lower case)."""
    base = BAD_SHEET_CHARS.sub("_", name).strip("'") or "sample"
    sheet, n = base[:SHEET_NAME_LIMIT], 1
    while sheet.lower() in taken:
        n += 1
        tag = f"~{n}"
        sheet = base[: SHEET_NAME_LIMIT - len(tag)] + tag
    return sheet


def read_samples(paths: Sequence[Path], label: str | None) -> list[Sample]:
    """Return one Sample per path with a unique name and sheet name."""
    seen: set[str] = set()
    sheets = set(RESERVED)
    samples = []
    for path in paths:
        name = sample_name(path, label)
        if not name:
            raise ValueError(f"{path} gives an empty sample name")
        if name.lower() == COMBINED:
            raise ValueError(f"Sample name '{name}' of {path} is reserved")
        if name.lower() in seen:
            raise ValueError(f"Sample name '{name}' of {path} is not unique")
        seen.add(name.lower())
        sheet = sheet_name(name, sheets)
        sheets.add(sheet.lower())
        if sheet != name:
            LOGGER.info("Sample %s is on sheet %s", name, sheet)
        samples.append(Sample(name, path, sheet))
    return samples


class Model:
    """Strata across samples and their pooled counts."""

    def __init__(self, samples: list[Sample]) -> None:
        """Index the strata of ``samples`` in first-seen order."""
        self.samples = samples
        self.names = [s.name for s in samples]
        self.pool = COMBINED if len(samples) > 1 else samples[0].name
        self.series = self.names + ([COMBINED] if len(samples) > 1 else [])
        self.keys = list(dict.fromkeys(k for s in samples for k in s.index))
        self.row = {k: i for i, k in enumerate(self.keys, start=2)}
        self.subsets = dict.fromkeys(k[2] for k in self.keys)
        self.aliases: dict[str, str | None] = {}
        for name in self.subsets:
            short = norm_subset(name)
            self.aliases[short] = None if short in self.aliases else name

    def resolve_subset(self, subset: str) -> str | None:
        """Prefer exact names and use only unambiguous aliases."""
        if subset in self.subsets:
            return subset
        return self.aliases.get(norm_subset(subset))

    def count(self, key: Key, column: str, who: str) -> int:
        """Return ``column`` of ``key`` for one sample or summed over all."""
        picked = [s for s in self.samples if who in (COMBINED, s.name)]
        return sum(s.data[key][column] for s in picked if key in s.data)

    def loss(self, key: Key, metric: str, who: str) -> float | None:
        """Return 1 minus recall, precision or F1, or None where undefined."""
        columns = ("TRUTH.TP", "TRUTH.TOTAL", "QUERY.TP", "QUERY.FP")
        tp, total, qtp, qfp = (self.count(key, c, who) for c in columns)
        recall = tp / total if total else None
        precision = qtp / (qtp + qfp) if qtp + qfp else None
        value = {RECALL: recall, PRECISION: precision}.get(metric)
        if metric == F1 and recall is not None and precision is not None:
            value = (
                2 * recall * precision / (recall + precision)
                if recall + precision
                else None
            )
        return None if value is None else 1 - value

    def key(
        self, kind: str, subtype: str = "*", subset: str = "*", filt: str = "PASS"
    ) -> Key | None:
        """Return the stratum key if any sample has it."""
        name = self.resolve_subset(subset)
        key = (kind, subtype, name or "", filt)
        return key if name is not None and key in self.row else None

    def need(self, kind: str) -> Key:
        """Return the overall PASS key of ``kind``, known to exist."""
        if key := self.key(kind):
            return key
        raise ValueError(f"No {kind} PASS row (Subtype *, Subset *)")

    def size_bins(self) -> dict[str, list[tuple[str, str]]]:
        """Return deletion and insertion (label, subtype) bins, small to large."""
        found: dict[str, list[tuple[int, str, str]]] = {"D": [], "I": []}
        for subtype in {k[1] for k in self.keys if k[0] == "INDEL"}:
            if match := SIZE_BIN.fullmatch(subtype):
                kind, low, high = match.groups()
                span = "+" if high == "PLUS" else f"-{high}"
                word = "Del" if kind == "D" else "Ins"
                found[kind].append((int(low), f"{word} {low}{span} bp", subtype))
        return {k: [(b, c) for _, b, c in sorted(v)] for k, v in found.items()}

    def gc_bins(self, pattern: str) -> list[tuple[str, str]]:
        """Return (label, subset) GC bins matching ``pattern``, low to high."""
        found = []
        for short in self.aliases:
            if self.resolve_subset(short) is None:
                continue
            if match := re.fullmatch(pattern, short):
                low, high = int(match[1]), match[2]
                if high:
                    found.append((low, f"{low}-{high}", short))
                else:
                    found.append(
                        (-1, f"<{low}", short)
                        if low < HIGH_GC
                        else (low, f">{low}", short)
                    )
        return [(b, c) for _, b, c in sorted(found)]


def nice_scale(top: float) -> tuple[float, float]:
    """Return a round axis maximum and step for values from 0 to ``top``."""
    if not top or top <= 0:
        return 0.01, 0.002
    raw = top * 1.1 / 7
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw * 0.999)
    return round(step * math.ceil(top * 1.1 / step - 1e-9), 10), round(step, 10)


def scale_of(losses: Iterable[float | None]) -> tuple[float, float]:
    """Return the nice scale of the defined ``losses``."""
    return nice_scale(max([v for v in losses if v is not None], default=0))


def loss_axis(word: str) -> str:
    """Return a loss axis title such as 'Recall loss (100% minus recall)'."""
    return f"{word.capitalize()} loss (100% minus {word})"


def crowded(categories: int, series: int) -> bool:
    """Return whether bars are too narrow for value labels."""
    return categories * series > MAX_LABELLED_BARS


def quoted(sheet: str) -> str:
    """Return a sheet name quoted for a formula."""
    return "'" + sheet.replace("'", "''") + "'"


def put(
    ws: Worksheet,
    ref: str,
    value: object,
    nf: str | None = None,
    bold: bool = False,
    size: int = SIZE,
    color: str | None = None,
    fill: str | None = None,
    align: str | None = None,
    wrap: bool = False,
) -> Cell:
    """Write and style one cell."""
    cell = ws[ref]
    cell.value = value
    cell.font = Font(
        name=FONT, size=size, bold=bold, color="FF" + color if color else None
    )
    if nf:
        cell.number_format = nf
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)
    if align or wrap:
        vertical = "center" if wrap else None
        cell.alignment = Alignment(
            horizontal=align, vertical=vertical, wrap_text=wrap or None
        )
    return cell


def header(ws: Worksheet, row: int, col0: int, names: Sequence[str], left: int) -> None:
    """Write bold grey headers from ``col0``; the first ``left`` align left."""
    for i, name in enumerate(names):
        ref, align = f"{col_letter(col0 + i)}{row}", "left" if i < left else "right"
        put(ws, ref, name, bold=True, fill=GREY, align=align, wrap=True)


def text_props(
    size: int = 1000, bold: bool = False, color: str = MUTED
) -> draw.CharacterProperties:
    """Return chart character properties."""
    font = draw.Font(typeface=FONT)
    return draw.CharacterProperties(sz=size, b=bold, solidFill=color, latin=font)


def rich(size: int = 1000, color: str = MUTED) -> RichText:
    """Return chart text properties."""
    props = text_props(size, color=color)
    paragraph = draw.Paragraph(
        pPr=draw.ParagraphProperties(defRPr=props), endParaRPr=props
    )
    return RichText(p=[paragraph])


def heading(
    text: str, size: int = 1000, bold: bool = False, color: str = MUTED
) -> Title:
    """Return a chart or axis title."""
    props = text_props(size, bold, color)
    run = draw.RegularTextRun(rPr=props, t=text)
    paragraph = draw.Paragraph(pPr=draw.ParagraphProperties(defRPr=props), r=[run])
    return Title(tx=Text(rich=RichText(p=[paragraph])), overlay=False)


class Report:
    """The workbook: sample tabs, combined, Charts and Chart data."""

    def __init__(
        self, model: Model, cfg: dict[str, Any], title: str, min_truth: int
    ) -> None:
        """Build every tab of the workbook."""
        self.m, self.cfg, self.title, self.min_truth = model, cfg, title, min_truth
        self.wb = Workbook()
        book: Any = self.wb
        book.remove(book.active)
        book._fonts = IndexedList([Font(name=FONT, size=SIZE, family=2)])
        book._named_styles["Normal"].font = book._fonts[0]
        self.dropped: list[str] = []
        self.absent: list[str] = []
        self.fallback = False
        self.next, self.row, self.on_page = 4, 0, 0
        self.colors = [
            SAMPLE_COLORS[i % len(SAMPLE_COLORS)] for i in range(len(model.names))
        ]
        self.write_samples()
        self.write_combined()
        self.ch = self.wb.create_sheet("Charts")
        self.cd = self.wb.create_sheet("Chart data")
        self.write_chart_data()
        self.write_charts()
        self.wb.active = self.wb.sheetnames.index("Charts")

    @property
    def chart_count(self) -> int:
        """Return the number of charts on the Charts tab."""
        sheet: Any = self.ch
        return len(sheet._charts)

    def write_samples(self) -> None:
        """Copy each sample's hap.py rows to its own tab."""
        for s in self.m.samples:
            ws = self.wb.create_sheet(s.sheet)
            for row in [s.header, *s.rows]:
                ws.append(row)
            for i, h in enumerate(s.header):
                cells = [len(str(r[i])) for r in s.rows[:300] if r[i] is not None]
                width = round(max([len(h), *cells]) * 0.85 + 2.4, 1)
                ws.column_dimensions[col_letter(i + 1)].width = (
                    45.8 if h == "Subset" else width
                )
            ws.sheet_format.defaultRowHeight = ROW_HEIGHT

    def write_combined(self) -> None:
        """Write the combined tab: formulas over the sample tabs."""
        m, ws = self.m, self.wb.create_sheet(COMBINED)
        cols = [(k, GREY) for k in KEYS]
        cols += [(f"{x}.{s}", "DCEBFB") for x in RATIOS for s in m.series]
        if len(m.names) == PAIR:
            cols += [(f"{x}.{m.names[1]}_minus_{m.names[0]}", "FCE4D8") for x in RATES]
        cols += [(f"{x}.{s}", "EFEFEF") for x in COUNTS for s in m.series]
        self.cc = {n: col_letter(i) for i, (n, _) in enumerate(cols, start=1)}
        widths = {"Type": 8, "Subtype": 11, "Subset": 48, "Filter": 8}
        for name, fill in cols:
            put(ws, self.cc[name] + "1", name, bold=True, fill=fill).border = Border(
                bottom=THIN
            )
            ws.column_dimensions[self.cc[name]].width = widths.get(
                name, len(name) * 1.15 + 4
            )
        plain = Font(name=FONT, size=SIZE)
        for key, r in m.row.items():
            for name, formula in self._combined_row(key, r).items():
                cell = ws[f"{self.cc[name]}{r}"]
                cell.value, cell.font = formula, plain
                if "_minus_" in name:
                    cell.number_format = "+0.000000;-0.000000;0.000000"
                elif name not in KEYS:
                    cell.number_format = (
                        "0.000000" if name.startswith("METRIC") else COUNT
                    )
        ws.freeze_panes = "E2"
        ws.auto_filter.ref = f"A1:{col_letter(len(cols))}{len(m.keys) + 1}"

    def _combined_row(self, key: Key, r: int) -> dict[str, str]:
        names = self.m.names
        here = [s for s in self.m.samples if key in s.index]

        def at(column: str, who: str) -> str:
            return f"{self.cc[f'{column}.{who}']}{r}"

        def raw(s: Sample, column: str) -> str:
            return f"{quoted(s.sheet)}!{s.col[column]}{s.index[key]}"

        f = {k: f"={raw(here[0], k)}" for k in KEYS}
        for x in COUNTS:
            f |= {f"{x}.{s.name}": f"={raw(s, x)}" for s in here}
            if len(names) > 1:
                f[f"{x}.{COMBINED}"] = f"=SUM({at(x, names[0])}:{at(x, names[-1])})"
        pooled: list[Sample | None] = [*here, None] if len(names) > 1 else [*here]
        for s in pooled:
            who = s.name if s else COMBINED
            g = {x: at(x, who) for x in RATIOS + COUNTS}
            rec, pre, qtp, qfp = g[RECALL], g[PRECISION], g["QUERY.TP"], g["QUERY.FP"]
            if s:
                v = {x: raw(s, x) for x in RATIOS}
                f1 = f'IF(ISNUMBER({v[F1]}),{v[F1]},"")'
            else:
                v = {RECALL: f"{g['TRUTH.TP']}/{g['TRUTH.TOTAL']}"}
                v[PRECISION] = f"{qtp}/({qtp}+{qfp})"
                v["METRIC.Frac_NA"] = f"{g['QUERY.UNK']}/{g['QUERY.TOTAL']}"
                f1 = f'IF({rec}+{pre}=0,"",2*{rec}*{pre}/({rec}+{pre}))'
            f[f"{RECALL}.{who}"] = f'=IF({g["TRUTH.TOTAL"]}=0,"",{v[RECALL]})'
            f[f"{PRECISION}.{who}"] = f'=IF({qtp}+{qfp}=0,"",{v[PRECISION]})'
            f[f"{F1}.{who}"] = f'=IF(OR({rec}="",{pre}=""),"",{f1})'
            na = v["METRIC.Frac_NA"]
            f[f"METRIC.Frac_NA.{who}"] = f'=IF({g["QUERY.TOTAL"]}=0,"",{na})'
        if len(names) == PAIR and len(here) == PAIR:
            a, b = names
            for x in RATES:
                both = f'OR({at(x, a)}="",{at(x, b)}="")'
                f[f"{x}.{b}_minus_{a}"] = f'=IF({both},"",{at(x, b)}-{at(x, a)})'
        return f

    def ref(self, name: str, key: Key) -> str:
        """Return the combined-tab cell of column ``name`` for ``key``."""
        return f"{COMBINED}!{self.cc[name]}{self.m.row[key]}"

    def dcol(self, group: str, who: str) -> int:
        """Return a Chart data column: the three losses, then truth, FN, FP."""
        series = self.m.series
        return 6 + (RATES + CHART_COUNTS).index(group) * len(series) + series.index(who)

    def dcell(self, group: str, who: str, row: int) -> str:
        """Return a Chart data cell reference."""
        return f"{col_letter(self.dcol(group, who))}{row}"

    def block(self, title: str, items: list[Item]) -> int:
        """Write one Chart data row per (label, key) and return the first row."""
        m, cd, first = self.m, self.cd, self.next + 2
        put(cd, f"A{self.next}", title, bold=True)
        heads = ["Label", *KEYS]
        heads += [
            f"{SHORT_LOSS.get(g, g)} {s}"
            for g in RATES + CHART_COUNTS
            for s in m.series
        ]
        header(cd, first - 1, 1, heads, 5)
        cd.row_dimensions[first - 1].height = 34
        for r, (label, key) in enumerate(items, start=first):
            put(cd, f"A{r}", label)
            for i, k in enumerate(KEYS, start=2):
                put(cd, f"{col_letter(i)}{r}", f"={self.ref(k, key)}")
            for who in m.series:
                for x in RATES + CHART_COUNTS:
                    q = self.ref(f"{x}.{who}", key)
                    if x in CHART_COUNTS:
                        put(cd, self.dcell(x, who, r), f"={q}", COUNT)
                    elif m.loss(key, x, who) is not None:
                        put(cd, self.dcell(x, who, r), f"=1-{q}", LOSS)
        self.next = first + len(items) + 1
        return first

    def small_table(
        self, title: str, heads: list[str], rows: list[list[Any]], formats: list[str]
    ) -> tuple[int, int]:
        """Write a titled Chart data table; return its first and last data rows."""
        cd, first = self.cd, self.next + 2
        put(cd, f"A{self.next}", title, bold=True)
        header(cd, first - 1, 1, heads, 1)
        for r, row in enumerate(rows, start=first):
            for i, (v, nf) in enumerate(
                zip(row, [None, *formats], strict=False), start=1
            ):
                if v is not None:
                    put(cd, f"{col_letter(i)}{r}", v, nf)
        self.next = first + len(rows) + 1
        return first, first + len(rows) - 1

    def all_keys(self, subset: str) -> list[Key] | None:
        """Return the PASS keys of ``subset`` per type, or None if one lacks it."""
        keys = [self.m.key(t, subset=subset) for t in self.types]
        return [k for k in keys if k] if all(keys) else None

    def triple(
        self, name: str, items: list[tuple[str, Key | None]], across: bool
    ) -> None:
        """Keep strata with enough truth variants for recall, precision, F1 charts."""
        keep = []
        for label, key in items:
            n = self.m.count(key, "TRUTH.TOTAL", self.m.pool) if key else 0
            if key is None:
                self.absent.append(f"{name}: {label}")
            elif n < self.min_truth:
                self.dropped.append(f"{name}: {label} ({n:,})")
            else:
                keep.append((label, key))
        if keep:
            first = self.block(name, keep)
            self.triples.append((name, keep, (first, first + len(keep) - 1), across))

    def write_chart_data(self) -> None:
        """Write the Chart data tab that every chart reads."""
        m, cd, cfg = self.m, self.cd, self.cfg
        put(cd, "A1", "Chart data from the combined tab", bold=True, size=14)
        put(
            cd,
            "A2",
            "Loss = 100% minus recall, precision or F1. Empty = undefined.",
        )
        self.types = [t for t in ("SNP", "INDEL") if m.key(t)]
        if not self.types:
            raise ValueError(
                "No PASS rows (Subtype *, Subset *, Filter PASS) for SNP or INDEL"
            )
        whole = [(f"{t}, PASS", m.need(t)) for t in self.types]
        self.w = self.block("Overall", whole)
        kinds = (("missed (FN)", "TRUTH.FN"), ("false (FP)", "QUERY.FP"))
        rows = [
            [f"{t} {word}"] + [f"={self.dcell(g, s, self.w + i)}" for s in m.names]
            for i, t in enumerate(self.types)
            for word, g in kinds
        ]
        heads = ["Error", *m.names]
        self.err = self.small_table(
            "Error counts, PASS calls", heads, rows, [COUNT] * len(m.names)
        )
        self._error_contexts()
        self.triples: list[tuple[str, list[Item], tuple[int, int], bool]] = []
        regions = self._regions()
        for t in self.types:
            items = [(lab, m.key(t, subset=s)) for lab, s in regions]
            self.triple(f"{t} by region", items, True)
        self.bins = m.size_bins()
        if "INDEL" in self.types:
            sizes = [(lab, m.key("INDEL", s)) for d in "DI" for lab, s in self.bins[d]]
            self.triple("INDEL by size", sizes, False)
            polymers = [
                (lab, m.key("INDEL", subset=s)) for lab, s in cfg["homopolymers"]
            ]
            self.triple("INDEL by homopolymer length", polymers, False)
        self._gc_content()
        for column, width in zip("ABCDE", (50, 14, 14, 46, 18), strict=True):
            cd.column_dimensions[column].width = width
        for i in range(6, 6 + 6 * len(m.series)):
            cd.column_dimensions[col_letter(i)].width = 16

    def _regions(self) -> list[tuple[str, str]]:
        """Return configured regions, or every other one if none fit."""
        cfg, m = self.cfg, self.m
        if any(m.key(t, subset=s) for _, s in cfg["regions"] for t in self.types):
            return cfg["regions"]
        skip = {m.resolve_subset(s) for _, s in cfg["homopolymers"]}
        skip |= {m.resolve_subset(s) for _, s in m.gc_bins(cfg["gc_pattern"])}
        found = [
            (short if m.aliases[short] is not None else name, name)
            for name in m.subsets
            if (short := norm_subset(name)) != "*"
            and name not in skip
            and any(m.key(t, subset=name) for t in self.types)
        ]
        if found:
            LOGGER.info(
                "No configured region is in the input; charting all %d regions",
                len(found),
            )
            self.fallback = True
        return found or cfg["regions"]

    def _error_contexts(self) -> None:
        m, pool, types = self.m, self.m.pool, self.types
        self.ctx: tuple[int, int] | None = None
        self.ctx_top: dict[str, tuple[float, str]] = {}
        ctx = []
        for lab, sub in self.cfg["error_contexts"]:
            if keys := self.all_keys(sub):
                ctx.append((lab, keys))
            else:
                self.absent.append(f"Error context: {lab}")

        def errors(key: Key) -> int:
            return m.count(key, "TRUTH.FN", pool) + m.count(key, "QUERY.FP", pool)

        def errs(row: int) -> str:
            fn, fp = (
                self.dcell("TRUTH.FN", pool, row),
                self.dcell("QUERY.FP", pool, row),
            )
            return f"({fn}+{fp})"

        def truth(row: int) -> str:
            return self.dcell("TRUTH.TOTAL", pool, row)

        totals = [errors(m.need(t)) for t in types]
        if not ctx or not all(totals):
            return
        items = [(f"{t}: {lab}", ks[i]) for i, t in enumerate(types) for lab, ks in ctx]
        first, rows = self.block("Error context", items), []
        for j, (lab, _) in enumerate(ctx):
            at = [(first + i * len(ctx) + j, self.w + i) for i in range(len(types))]
            share = [f"={errs(r)}/{errs(w)}" for r, w in at]
            blank_without_truth = [
                f'=IF({truth(w)}=0,"",{truth(r)}/{truth(w)})' for r, w in at
            ]
            rows.append([lab, *share, *blank_without_truth])
        heads = ["Context", *types, *(f"{t} truth share" for t in types)]
        title = "Errors (FN + FP) by context. Contexts can overlap."
        self.ctx = self.small_table(title, heads, rows, ["0.0%"] * 2 * len(types))
        for i, t in enumerate(types):
            self.ctx_top[t] = max((errors(ks[i]) / totals[i], lab) for lab, ks in ctx)

    def _gc_content(self) -> None:
        m, pool, types = self.m, self.m.pool, self.types
        self.gc: tuple[int, int] | None = None
        self.gc_items: list[tuple[str, list[Key]]] = []
        for lab, sub in m.gc_bins(self.cfg["gc_pattern"]):
            if not (keys := self.all_keys(sub)):
                continue
            if (
                low := min(m.count(k, "TRUTH.TOTAL", pool) for k in keys)
            ) < self.min_truth:
                self.dropped.append(f"GC content: {lab}% ({low:,})")
            else:
                self.gc_items.append((lab, keys))
        gc = self.gc_items
        if len(gc) < MIN_GC_BINS:
            return
        firsts = [
            self.block(f"{t} by GC", [(lab, ks[i]) for lab, ks in gc])
            for i, t in enumerate(types)
        ]
        heads = ["GC % of region"]
        heads += [f"{n} loss {t}" for n in ("Recall", "Precision", "F1") for t in types]
        rows = [
            [lab]
            + [
                f"={self.dcell(x, pool, f + j)}"
                if m.loss(ks[i], x, pool) is not None
                else None
                for x in RATES
                for i, f in enumerate(firsts)
            ]
            for j, (lab, ks) in enumerate(gc)
        ]
        self.gc = self.small_table(
            "Loss by GC content", heads, rows, [LOSS] * 3 * len(types)
        )

    def chart(
        self,
        col: str,
        title: str,
        ytitle: str,
        rows: tuple[int, int],
        series: ChartSeries,
        nf: str,
        scale: tuple[float, float] | None = None,
        horizontal: bool = False,
        line: bool = False,
        labels: bool = True,
        xtitle: str | None = None,
        height: float = CHART_HEIGHT,
    ) -> None:
        """Add a bar or line chart of Chart data ``rows`` at column ``col``."""
        first, last = rows
        c: Any = LineChart() if line else BarChart()
        if not line:
            c.type = "bar" if horizontal else "col"
            c.gapWidth = 60 if last - first < FEW_BARS or horizontal else 35
            c.overlap = -5
        for column, color, name in series:
            ref = Reference(self.cd, min_col=column, min_row=first, max_row=last)
            s: Any = Series(ref, title=name)
            if line:
                s.graphicalProperties = Shape(ln=Line(solidFill=color, w=25400))
                s.smooth, s.marker.symbol, s.marker.size = False, "circle", 8
                edge = Line(solidFill="FFFFFF", w=9525)
                s.marker.graphicalProperties = Shape(solidFill=color, ln=edge)
            else:
                s.graphicalProperties = Shape(solidFill=color, ln=Line(noFill=True))
                s.invertIfNegative = False
                if labels:
                    text = rich(900, DARK)
                    s.dLbls = DataLabelList(
                        showVal=True, numFmt=nf, txPr=text, **HIDDEN_LABEL_PARTS
                    )
                    s.dLbls.position = "outEnd"
            c.series.append(s)
        c.set_categories(Reference(self.cd, min_col=1, min_row=first, max_row=last))
        c.title = heading(title, 1300, True, DARK)
        c.y_axis.title = heading(ytitle)
        if xtitle:
            c.x_axis.title = heading(xtitle)
        if len(series) > 1:
            c.legend.position, c.legend.overlay, c.legend.txPr = "t", False, rich()
        else:
            c.legend = None
        c.roundedCorners = False
        for axis in (c.x_axis, c.y_axis):
            axis.delete, axis.majorTickMark, axis.txPr = False, "none", rich()
        y, fine = c.y_axis, scale is not None and scale[1] < FINE_STEP
        y.number_format = "0.00%" if nf == LOSS and not fine else nf
        y.numFmt.sourceLinked, y.scaling.min = False, 0
        if scale:
            y.scaling.max, y.majorUnit = scale
        y.majorGridlines.spPr = Shape(ln=Line(solidFill=GREY, w=6350))
        y.graphicalProperties = Shape(ln=Line(noFill=True))
        c.x_axis.graphicalProperties = Shape(ln=Line(solidFill="C2C2C2", w=9525))
        if horizontal:
            c.x_axis.scaling.orientation, y.crosses = "maxMin", "max"
        c.graphical_properties = Shape(solidFill="FFFFFF", ln=Line(solidFill=GREY))
        c.width, c.height = 18, height
        self.ch.add_chart(c, f"{col}{self.row}")

    def by_sample(self, group: str) -> ChartSeries:
        """Return one Chart data series of ``group`` per sample."""
        names = self.m.names
        return list(
            zip([self.dcol(group, s) for s in names], self.colors, names, strict=True)
        )

    def by_type(self, start: int) -> ChartSeries:
        """Return one series per variant type from column ``start``."""
        colors = [TYPE_COLORS[t] for t in self.types]
        columns = range(start, start + len(self.types))
        return list(zip(columns, colors, self.types, strict=True))

    def table(self, col0: int, items: list[Item]) -> int:
        """Write a summary table linked to the combined tab; return the next row."""
        ws, r = self.ch, 5
        heads = ["Variant", "Sample", "Recall", "Precision", "F1", "TP", "FN", "FP"]
        header(ws, 4, col0, heads, 2)
        ws.row_dimensions[4].height = ROW_HEIGHT
        for label, key in items:
            for who in self.m.series:
                bold = who == COMBINED
                put(ws, f"{col_letter(col0)}{r}", label)
                put(ws, f"{col_letter(col0 + 1)}{r}", who)
                for i, x in enumerate(RATES + TABLE_COUNTS, start=col0 + 2):
                    q, ref = self.ref(f"{x}.{who}", key), f"{col_letter(i)}{r}"
                    if x in RATES:
                        put(
                            ws,
                            ref,
                            f'=IF(ISNUMBER({q}),{q},"n/a")',
                            LOSS,
                            bold,
                            align="right",
                        )
                    else:
                        put(ws, ref, f"={q}", COUNT, bold)
                r += 1
            for i in range(col0, col0 + 8):
                ws[f"{col_letter(i)}{r - 1}"].border = Border(bottom=THIN)
        return r

    def next_row(self, height: float = CHART_HEIGHT) -> None:
        """Move below a row of charts, with a page break after every two."""
        self.row += math.ceil((height / 2.54 * 72 + 48) / ROW_HEIGHT)
        self.on_page += 1
        if self.on_page % 2 == 0:
            self.ch.row_breaks.append(Break(id=self.row - 1))

    def write_charts(self) -> None:
        """Write the Charts tab: summary tables, charts and notes."""
        ws, m, names, types = self.ch, self.m, self.m.names, self.types
        sheet: Any = ws
        sheet.sheet_view.showGridLines = False
        sheet.sheet_format.defaultRowHeight, sheet.sheet_format.customHeight = (
            ROW_HEIGHT,
            True,
        )
        ws.column_dimensions["A"].width = 3
        for i in range(2, 29):
            ws.column_dimensions[col_letter(i)].width = 14 if i in (2, 11, 20) else 11
        put(ws, "B1", self.title, bold=True, size=18)
        put(ws, "B2", "PASS calls", color=MUTED)
        ws.row_dimensions[1].height, ws.row_dimensions[4].height = 24, 34
        end = self.table(2, [(t, m.need(t)) for t in types])
        for col0, kind in ((11, "D"), (20, "I")) if "INDEL" in types else ():
            if items := [
                (lab, k) for lab, s in self.bins[kind] if (k := m.key("INDEL", s))
            ]:
                end = max(end, self.table(col0, items))
        self.row = end + 1
        tail = {1: "", 2: ", both samples"}.get(len(names), ", all samples")

        n = 2 * len(types)
        errors = list(zip(range(2, 2 + len(names)), self.colors, names, strict=True))
        title = "Errors by type and sample" if len(names) > 1 else "Errors by type"
        labels = not crowded(n, len(names))
        self.chart(
            "B", title, "Number of errors", self.err, errors, COUNT, labels=labels
        )
        if self.ctx:
            title = f"Errors by genomic context{tail}"
            self.chart("K", title, "Share of FN + FP", self.ctx, self.by_type(2), "0%")
        rows, labels = (self.w, self.w + len(types) - 1), not crowded(2, len(names))
        f1_axis = loss_axis("F1")
        self.chart(
            "T",
            "F1 loss by type and sample" if len(names) > 1 else "F1 loss by type",
            f1_axis,
            rows,
            self.by_sample(F1),
            LOSS,
            labels=labels,
        )
        self.next_row()

        for name, items, rows, across in self.triples:
            scale = scale_of(
                m.loss(k, x, s) for _, k in items for x in RATES for s in names
            )
            height = (
                max(CHART_HEIGHT, 4.5 + 0.42 * len(items) * len(names))
                if across
                else CHART_HEIGHT
            )
            labels = across or not crowded(len(items), len(names))
            for col, word, x in PANELS:
                title, series = f"{name}: {word} loss", self.by_sample(x)
                self.chart(
                    col,
                    title,
                    loss_axis(word),
                    rows,
                    series,
                    "0.00%",
                    scale,
                    across,
                    labels=labels,
                    height=height,
                )
            if not across and len(items) * len(names) > MAX_PRECISE_BARS:
                span = range(rows[0], rows[1] + 1)
                cells: list[Any] = [
                    self.cd[self.dcell(x, s, r)]
                    for r in span
                    for x in RATES
                    for s in names
                ]
                for cell in cells:
                    cell.number_format = "0.00%"
            self.next_row(height)

        if self.gc:
            pool = m.pool
            items = [
                (f"{t}, GC {lab}%", ks[i])
                for lab, ks in self.gc_items
                for i, t in enumerate(types)
            ]
            scale = scale_of(m.loss(key, x, pool) for _, key in items for x in RATES)
            nf = "0.0%" if scale[1] >= SMALL_LOSS else "0.00%"
            for j, (col, word, _) in enumerate(PANELS):
                series = self.by_type(2 + j * len(types))
                self.chart(
                    col,
                    f"GC content{tail}: {word} loss",
                    loss_axis(word),
                    self.gc,
                    series,
                    nf,
                    scale,
                    line=True,
                    xtitle="GC % of region",
                )
            self.next_row()

        self._notes(names)

    def _notes(self, names: list[str]) -> None:
        ws, m = self.ch, self.m
        notes: list[str] = [
            n for i, n in enumerate(NOTES) if i != POOLED_NOTE or len(names) > 1
        ]
        if self.dropped:
            few = f"Excluded from charts, fewer than {self.min_truth:,} true variants"
            notes.append(f"{few}: {'; '.join(self.dropped)}.")
        if self.fallback:
            notes.append(
                "No configured region is in the input, so regions are charted "
                "under their hap.py names. Use --config to choose and label them."
            )
        if self.absent:
            notes.append(f"Not in the input files: {'; '.join(self.absent)}.")
        notes += [
            f"{s.name} lacks {gap:,} of {len(m.keys):,} strata. On those rows, "
            "combined covers only the other samples."
            for s in m.samples
            if (gap := len(m.keys) - len(s.index))
        ]
        put(ws, f"B{self.row}", "Notes", bold=True)
        for r, text in enumerate(notes, start=self.row + 1):
            cell = put(ws, f"B{r}", text)
            if len(text) > WRAP_NOTE:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                ws.merge_cells(f"B{r}:AA{r}")
                ws.row_dimensions[r].height = ROW_HEIGHT * math.ceil(
                    len(text) / WRAP_NOTE
                )
        ws.print_area = f"A1:AB{self.row + 1 + len(notes)}"
        sheets: list[Any] = [self.cd, self.wb[COMBINED]]
        for sheet in sheets:
            sheet.sheet_format.defaultRowHeight = ROW_HEIGHT
        for page in sheets[:1] + [ws]:
            page.page_setup.orientation = "landscape"
            page.page_setup.fitToWidth, page.page_setup.fitToHeight = 1, 0
            page.sheet_properties.pageSetUpPr.fitToPage = True


def load_config(path: Path | None) -> dict[str, Any]:
    """Return DEFAULTS updated from a JSON file, raising ValueError if invalid."""
    cfg = json.loads(json.dumps(DEFAULTS))
    if path is None:
        return cfg
    try:
        user = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Cannot read config {path}: {error}") from error
    if type(user) is not dict:
        raise ValueError(f"{path} must hold a JSON object")
    if unknown := sorted(map(str, set(user) - set(DEFAULTS))):
        known = ", ".join(DEFAULTS)
        raise ValueError(
            f"Unknown setting in {path}: {', '.join(unknown)}. Known: {known}"
        )
    cfg.update(user)
    for name in ("regions", "error_contexts", "homopolymers"):
        pairs = cfg[name]
        if not isinstance(pairs, list) or not all(
            isinstance(x, list)
            and len(x) == PAIR
            and all(isinstance(y, str) for y in x)
            for x in pairs
        ):
            raise ValueError(
                f"{name} in {path} must be a list of [label, subset] pairs"
            )
    try:
        groups = re.compile(cfg["gc_pattern"]).groups
    except (re.error, TypeError) as error:
        raise ValueError(
            f"gc_pattern in {path} is not a valid pattern: {error}"
        ) from error
    if groups != PAIR:
        raise ValueError(f"gc_pattern in {path} needs two groups: low and high GC")
    return cfg


def parse_args() -> argparse.Namespace:
    """Parse and check the command line."""
    parser = argparse.ArgumentParser(
        prog="summarise-strata",
        description="Write an Excel report of hap.py extended.csv.",
    )
    add = parser.add_argument
    add("inputs", nargs="*", type=Path, help="hap.py extended.csv")
    add(
        "--output",
        type=Path,
        help="Output .xlsx (default: strata_summary[_<label>].xlsx)",
    )
    add("--label", help="Drop .<label> from sample names, e.g. raw or curated")
    add("--min-truth", type=int, default=100, help="Least truth variants to chart")
    add(
        "--title",
        default="Small variant calling performance",
        help="Charts tab heading",
    )
    add("--config", type=Path, help="JSON file changing which regions are charted")
    add("--list-subsets", action="store_true", help="Print region names and stop")
    add("--write-config", type=Path, metavar="FILE", help="Write --config defaults")
    args = parser.parse_args()
    if args.write_config:
        return args
    if not args.inputs:
        parser.error("give at least one hap.py extended.csv")
    suffix = f"_{args.label}" if args.label else ""
    args.output = args.output or Path(f"strata_summary{suffix}.xlsx")
    if not args.list_subsets and args.output.suffix.lower() != ".xlsx":
        parser.error(f"--output must be an .xlsx file, not {args.output}")
    if args.min_truth < 0:
        parser.error(f"--min-truth must be >= 0, not {args.min_truth}")
    return args


def main() -> None:
    """Write the report, exiting 1 on invalid input."""
    args = parse_args()
    setup_logging()
    if args.write_config:
        args.write_config.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
        LOGGER.info("Wrote %s", args.write_config)
        return
    try:
        cfg = load_config(args.config)
        model = Model(read_samples(args.inputs, args.label))
        if args.list_subsets:
            print("\n".join(sorted({k[2] for k in model.keys}, key=str.lower)))
            return
        if len(model.names) > len(SAMPLE_COLORS):
            LOGGER.warning("Charts reuse colours beyond %d samples", len(SAMPLE_COLORS))
        for s in model.samples:
            if gap := len(model.keys) - len(s.index):
                LOGGER.warning(
                    "%s lacks %d of %d strata; combined uses the other samples there",
                    *(s.name, gap, len(model.keys)),
                )
        report = Report(model, cfg, args.title, args.min_truth)
    except ValueError as error:
        LOGGER.error(str(error))
        sys.exit(1)
    if report.absent:
        LOGGER.warning("Not in the inputs, not charted: %s", "; ".join(report.absent))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report.wb.save(args.output)
    LOGGER.info(
        "Wrote %s: %d sample(s), %d strata, %d charts",
        *(args.output, len(model.samples), len(model.keys), report.chart_count),
    )


if __name__ == "__main__":
    main()
