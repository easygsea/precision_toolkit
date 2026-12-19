# Containerized Tools

These third-party command-line tools are packaged in the Precision Toolkit container
image. Run them with `apptainer exec`, binding the host paths that hold your data (see
Apptainer's
[bind paths](https://apptainer.org/docs/user/main/bind_paths_and_mounts.html#user-defined-bind-paths)):

```bash
apptainer exec -B <data_path> </path/to/precision_toolkit.sif> <tool> [args...]
```

See [Using Containerized Tools](../../README.md#using-containerized-tools) to download
the image for your release; a workflow run may already have cached it. The image targets
Linux on amd64 only.

## Included tools

- `bcftools` (v1.21) -- utilities for VCF/BCF manipulation and querying.
  https://github.com/samtools/bcftools/blob/1.21/README.md
- `bedops` (v2.4.41) -- high-performance tools for genomic feature arithmetic and set
  operations. https://github.com/bedops/bedops/blob/v2.4.41/README.md
- `bedtools` (v2.31.0) -- flexible genome arithmetic utilities.
  https://github.com/arq5x/bedtools2/blob/v2.31.0/README.md
- `d2` (v0.7.0) -- diagram compiler/renderer for `.d2` files.
  https://github.com/terrastruct/d2/blob/v0.7.0/README.md
- `hap.py` (v0.3.15) -- small variant comparison and benchmarking toolkit.
  https://github.com/Illumina/hap.py/blob/v0.3.15/README.md
- `htslib` (v1.21) -- low-level C library for high-throughput sequencing data and
  associated utilities. https://github.com/samtools/htslib/blob/1.21/README.md
- `mafft` (v7.505-1) -- multiple sequence alignment program.
  https://mafft.cbrc.jp/alignment/software
- `python` (v3.13.12) -- Python interpreter used by many utilities and helper scripts.
  https://docs.python.org/3.13
- `rtg` (RTG Tools) -- present via the `hap.py` packaging used in the base image;
  consult the `hap.py` documentation at the same tag:
  https://github.com/Illumina/hap.py/blob/v0.3.15/README.md
- `samtools` (v1.21) -- SAM/BAM/CRAM processing utilities.
  https://github.com/samtools/samtools/blob/1.21/README.md
- `truvari` (v5.4.0) -- toolkit for structural variant benchmarking, merging, and
  annotation. https://github.com/ACEnglish/truvari/blob/v5.4.0/README.md
- `uv` (v0.13.5) -- fast Python package and project manager used internally by the
  toolkit to provision reproducible environments.
  https://github.com/astral-sh/uv/blob/0.13.5/README.md
- `witty.er` (v0.5.2) -- structural variant benchmarking tool.
  https://github.com/Illumina/witty.er/blob/v0.5.2/README.md

## Examples

Render a D2 diagram from `/data` to an SVG in the current directory:

```bash
apptainer exec -B /data -B "$(pwd)":/output /path/to/precision_toolkit.sif \
    d2 /data/<d2_diagram_file> /output/<output_svg>
```

Compress a VCF in the current directory with `bcftools`:

```bash
apptainer exec -B "$(pwd)" /path/to/precision_toolkit.sif bcftools view <input_vcf> -Oz -o <output_vcf>
```

For behavior details, see the upstream links above or run the tool's `--help` inside the
container.
