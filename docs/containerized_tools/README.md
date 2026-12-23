# Containerized Tools

The Precision Toolkit image (Linux, amd64 only) bundles these tools.
[Use the SIF installed with the code](../../README.md#quick-start) or a workflow's
cached copy, and bind your data paths
([bind paths](https://apptainer.org/docs/user/main/bind_paths_and_mounts.html#user-defined-bind-paths)):

```bash
apptainer exec -B <data_path> </path/to/precision_toolkit.sif> <tool> [args...]
apptainer exec -B "$(pwd)" /path/to/precision_toolkit.sif bcftools view <input_vcf> -Oz -o <output_vcf>
```

- [`bcftools`](https://github.com/samtools/bcftools/blob/1.21/README.md) 1.21: VCF/BCF
  manipulation
- [`bedops`](https://github.com/bedops/bedops/blob/v2.4.41/README.md) 2.4.41: genomic
  feature set operations
- [`bedtools`](https://github.com/arq5x/bedtools2/blob/v2.31.0/README.md) 2.31.0: genome
  arithmetic
- [`d2`](https://github.com/terrastruct/d2/blob/v0.7.0/README.md) 0.7.0: diagram
  compiler
- [`hap.py`](https://github.com/Illumina/hap.py/blob/v0.3.15/README.md) 0.3.15: small
  variant benchmarking, with indel size bins split at 25 and 50 bp
- [`htslib`](https://github.com/samtools/htslib/blob/1.21/README.md) 1.21: HTS library,
  `bgzip`, `tabix`
- [`mafft`](https://mafft.cbrc.jp/alignment/software) 7.505-1: multiple sequence
  alignment
- [`python`](https://docs.python.org/3.13) 3.13.12: interpreter
- [`rtg`](https://github.com/Illumina/hap.py/blob/v0.3.15/README.md) 3.12.1: RTG Tools,
  bundled with hap.py
- [`samtools`](https://github.com/samtools/samtools/blob/1.21/README.md) 1.21:
  SAM/BAM/CRAM processing
- [`truvari`](https://github.com/ACEnglish/truvari/blob/v5.4.0/README.md) 5.4.0: SV
  benchmarking, merging, annotation
- [`uv`](https://github.com/astral-sh/uv/blob/0.13.5/README.md) 0.13.5: Python
  environments
- [`witty.er`](https://github.com/Illumina/witty.er/blob/v0.5.2/README.md) 0.5.2.0: SV
  benchmarking

Run a tool's `--help` inside the container for details.
