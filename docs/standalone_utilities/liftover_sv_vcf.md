# Structural Variant VCF Liftover Tool

`liftover_sv_vcf.sh` lifts structural variant VCFs (SVs, CNVs, breakends, imprecise
intervals) between assemblies, e.g. hg19 to hg38, via BED and UCSC liftOver, keeping all
other VCF content. For SNVs and indels, consider Picard's LiftoverVcf.

## Prerequisites

- The UCSC [liftOver](https://genome.ucsc.edu/cgi-bin/hgLiftOver) binary on `PATH`.
- GNU `awk` (on macOS, install `gawk` as the `awk` on `PATH`).
- A decompressed chain file, e.g.
  `gunzip -c https://hgdownload.soe.ucsc.edu/goldenPath/hg19/liftOver/hg19ToHg38.over.chain.gz > hg19ToHg38.over.chain`
  or
  `gunzip -c https://hgdownload.soe.ucsc.edu/goldenPath/hg38/liftOver/hg38ToHg19.over.chain.gz > hg38ToHg19.over.chain`;
  contig lengths are read from it as plain text.

## Usage

```bash
<path/to/precision_toolkit>/src/precision_toolkit/cli/liftover_sv_vcf.sh input.vcf output.vcf chain_file.chain \
    [--temp-dir /path/to/temp] [--keep-temp] [--verbose]
```

| Option            | Description                                | Default                 |
| ----------------- | ------------------------------------------ | ----------------------- |
| `-t, --temp-dir`  | Temporary directory for intermediate files | `./temp_liftover_<PID>` |
| `-k, --keep-temp` | Keep temporary files                       | False                   |
| `-v, --verbose`   | Verbose logging                            | False                   |
| `-h, --help`      | Show help                                  |                         |

Input is VCF 4.2, plain or gzipped, single- or multi-sample, in the chain file's source
assembly and chromosome naming (e.g. "chr1" vs "1"). The output keeps the header and
sample data and holds only variants that mapped.

## Troubleshooting

- `UCSC liftOver utility not found in PATH` or `Chain file not found`: see
  [Prerequisites](#prerequisites) or fix the path.
- `Failed to map: N variants`: no target coordinates; inspect `unmapped.bed` in the
  temporary directory with `--keep-temp`.
- Few or no variants mapped: match VCF chromosome names to the chain file.
