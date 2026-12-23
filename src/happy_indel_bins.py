"""Split hap.py's 16+ bp indel bins at 25 and 50 bp, run in its source tree."""

import re
from pathlib import Path

BINS = [
    ("1_5", 1, 5),
    ("6_15", 6, 15),
    ("16_25", 16, 25),
    ("26_50", 26, 50),
    ("51_PLUS", 51, None),
]
NAMES = [kind + name for kind in "IDC" for name, _, _ in BINS]


def patch(path: str, pattern: str, replacement: str) -> None:
    """Replace the single match of ``pattern`` in ``path``."""
    file = Path(path)
    text, count = re.subn(pattern, replacement, file.read_text(), flags=re.DOTALL)
    if count != 1:
        raise SystemExit(f"{path}: expected one match for {pattern!r}, found {count}")
    file.write_text(text)


def size_bins(kind: str, size: str) -> str:
    """Return the C++ if/else chain that records the bin of an indel."""
    lines = []
    for index, (name, low, high) in enumerate(BINS):
        test = f"{size} >= {low}" + (f" && {size} <= {high}" if high else "")
        mark = f"extra_counts_seen.insert(XC_NAMES[XC_{kind}{name}]);"
        lines.append(f"{'else ' * bool(index)}if({test}) {{ {mark} }}")
    return "\n".join(lines) + "\n"


stats = "src/c++/lib/variant/VariantStatistics.cpp"
counts = "".join(f"const int XC_{name} = {i};\n" for i, name in enumerate(NAMES, 2))
names = "".join(f'    "{name.lower()}",\n' for name in NAMES)
names += '    "unknown",\n' * (30 - len(NAMES))
names += "};\n\nstatic const int XC_COUNTS = 32;"
patch(stats, r"const int XC_I1_5 = 2;.*?XC_C16_PLUS = 10;\n", counts)
patch(stats, r'    "i1_5",\n.*?XC_COUNTS = 16;', names)
for kind, size in (("I", "total_ins"), ("D", "total_del"), ("C", "total_indel")):
    patch(
        stats,
        rf"if\({size} > 0 && {size} <= 5\).*?XC_{kind}16_PLUS\]\);\s*}}\n",
        size_bins(kind, size),
    )
patch(
    "src/c++/include/helpers/Roc.hh",
    r"    static const uint64_t OBS_FLAG_I1_5 .*?OBS_FLAG_C16_PLUS = 0x10000;\n",
    "".join(
        f"    static const uint64_t OBS_FLAG_{name} = {0x100 << i:#x};\n"
        for i, name in enumerate(NAMES)
    ),
)
patch(
    "src/c++/lib/tools/Roc.cpp",
    r'            else if\(b == "i1_5"\).*?OBS_FLAG_C16_PLUS;\s*}\n',
    "".join(
        f'            else if(b == "{name.lower()}") {{ result |= OBS_FLAG_{name}; }}\n'
        for name in NAMES
    ),
)
patch(
    "src/c++/lib/tools/RocOutput.cpp",
    r'        {"I1_5",.*?{"C16_PLUS",  roc::OBS_FLAG_C16_PLUS},\n',
    "".join(f'        {{"{name}", roc::OBS_FLAG_{name}}},\n' for name in NAMES),
)
