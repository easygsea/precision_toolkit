# Variant Benchmark (Diagnostic Metrics - Concordance, Sensitivity, Precision, F1 Score)

The variant benchmark module compares variant calls between truth and query VCF files
across multiple samples using either [hap.py](https://github.com/Illumina/hap.py),
[som.py](https://github.com/Illumina/hap.py/blob/master/doc/sompy.md),
[Truvari](https://github.com/ACEnglish/truvari), or
[witty.er](https://github.com/Illumina/witty.er), and calculates diagnostic metrics
including concordance, sensitivity, precision, and F1 score.

By default, all metrics and, where applicable, their confidence intervals (CIs) are
calculated.

## Quick Start

Small variant benchmark:

```bash
nextflow run main.nf \
--workflows variant_benchmark \
--truth_dir <path/to/truth_vcf_dir> \
--query_dir <path/to/query_vcf_dir> \
--variant_benchmark_engine happy \
--genome_ref <path/to/genome_ref>
```

Large variant benchmark (`--genome_ref` is required for Truvari, not for witty.er):

```bash
nextflow run main.nf \
--workflows variant_benchmark \
--truth_dir <path/to/truth_vcf_dir> \
--query_dir <path/to/query_vcf_dir> \
--variant_benchmark_engine <truvari|wittyer> \
--genome_ref <path/to/genome_ref>
```

To exclude known spurious variants from either benchmark, add
`--spurious_variants_vcf <path/to/spurious_variants_vcf>` (see
[Spurious Variant Filtering](#spurious-variant-filtering)).

Custom small variant benchmark:

```bash
nextflow run main.nf \
--workflows variant_benchmark \
--truth_dir <path/to/truth_vcf_dir> \
--query_dir <path/to/query_vcf_dir> \
--variant_benchmark_engine happy \
--genome_ref <path/to/genome_ref> \
--diagnostic_metrics "sensitivity precision" \
--happy_options="--write-vcf --write-counts --pass-only"
```

Custom large variant benchmark using Truvari bench + refine. Refine runs only when
`--truvari_bench_options` leaves out `--sizemax -1` (or `--sizemax=-1`), so Truvari's
default maximum size filter applies:

```bash
nextflow run main.nf \
--workflows variant_benchmark \
--truth_dir <path/to/truth_vcf_dir> \
--query_dir <path/to/query_vcf_dir> \
--variant_benchmark_engine truvari \
--genome_ref <path/to/genome_ref> \
--diagnostic_metrics "sensitivity precision" \
--truvari_bench_options="--passonly --refdist 5000 --chunksize 10000" \
--enable_refine
```

Custom large variant benchmark using witty.er:

```bash
nextflow run main.nf \
--workflows variant_benchmark \
--truth_dir <path/to/truth_vcf_dir> \
--query_dir <path/to/query_vcf_dir> \
--variant_benchmark_engine wittyer \
--diagnostic_metrics "sensitivity precision" \
--evaluationMode SimpleCounting \
--includedFilters PASS \
--percentDistance 0.2 \
--bpDistance 1000
```

## Variant Benchmark Manual

- [Variant Benchmark Parameters](#variant-benchmark-parameters)
- [VCF Comparison Engine Selection Guidelines](#vcf-comparison-engine-selection-guidelines)
- [Spurious Variant Filtering](#spurious-variant-filtering)
- [Stratified hap.py Metrics](#stratified-happy-metrics)
- [Variant Benchmark Output](#variant-benchmark-output)
- [Diagnostic Metrics Manual Curation](#diagnostic-metrics-manual-curation)

### Variant Benchmark Parameters

**Workflow Parameters**

- Please see [General Workflow Parameters](./README.md#general-workflow-parameters) for
  workflow-level parameters.

**Required Parameters:**

- `--workflows variant_benchmark`: Required parameter to run variant_benchmark workflow.
- `--truth_dir`: The directory containing truth VCF files (ground truth). These must be
  named as <sample>.truth.vcf or <sample>.truth.vcf.gz.
- `--query_dir`: The directory containing query VCF files (the test or experimental
  dataset). These must be named as <sample>.query.vcf or <sample>.query.vcf.gz.
- `--variant_benchmark_engine`: Analysis engine for variant benchmark (`happy`, `sompy`,
  `truvari`, or `wittyer`, default: `happy`).
- `--genome_ref`: Required for hap.py, som.py and Truvari: Reference genome FASTA file.

**Note**: Each truth VCF is expected to be paired with a single query VCF per sample. If
multiple query VCFs are present for a given sample, only the first matching query VCF
will be used.

**Optional Parameters:**

- `--diagnostic_metrics`: Diagnostic metrics to calculate (default: all metrics:
  'concordance sensitivity precision f1_score'). Multiple values must be passed as a
  quoted space-separated list. F1 score does not have a confidence interval.
- `--variant_benchmark_subdir`: Subdirectory for variant benchmark results (default:
  `variant_benchmark`).
- `--happy_engine`: hap.py engine to use (default: `vcfeval`) Options: `vcfeval`,
  `xcmp`, `scmp-distance`, `scmp-somatic`. Note: `vcfeval` mode only evaluates PASS
  variants as hap.py does not support `vcfeval --all-records`.
- `--happy_options`: Additional hap.py options (default: `--write-vcf --write-counts`).
  Must quote the string and use = to assign the value.
- `--stratification_tsv`: hap.py only. Stratification index for
  [Stratified hap.py Metrics](#stratified-happy-metrics) (default: `null`, off). Needs
  `--write-vcf` in `--happy_options`, as by default.
- `--indel_size_bins`: hap.py only. Contiguous indel bins from 1, ending open-ended
  (default: `'1 2-25 26-49 50+'`).
- `--sompy_options`: Additional som.py options (default: `--include-nonpass`). Must
  quote the string and use = to assign the value.
- `--truvari_bench_options`: Additional Truvari bench options (default:
  `--refdist 5000 --chunksize 10000 --sizemax -1`). Must quote the string and use = to
  assign the value.
  - Note that Truvari performs
    [size filtering](https://github.com/ACEnglish/truvari/wiki/bench#size-filtering)
    before benchmarking. Variants that do not meet the thresholds will be filtered out
    and excluded from final counts, which can be misleading. To avoid this,
    `--sizemax=-1` is set by default in the variant benchmark workflow, disabling max
    size filtering.
    [Performance issues](https://github.com/ACEnglish/truvari/issues/287#issuecomment-3085666675)
    have been noted previously, thus `--sizemax -1` cannot be used together with
    `--enable_refine`: the workflow logs a warning and skips refine when
    `--truvari_bench_options` contains `--sizemax -1` or `--sizemax=-1`.
- `--truvari_refine_options`: Additional Truvari refine options (default:
  `--use-original-vcfs`). Must quote the string and use = to assign the value.
- `--enable_refine`: Option to run Truvari refine after Truvari bench (default:
  `false`).
- `--wittyer_options`: Additional witty.er options (default: auto-generated from
  parameters below). Must quote the string and use = to assign the value.
- `--evaluationMode`: witty.er parameter: Evaluation mode (default:
  `CrossTypeAndSimpleCounting`) Options: `CrossTypeAndSimpleCounting`, `SimpleCounting`,
  `GenotypeMatching`. Note that GenotypeMatching corresponds to the Default option in
  witty.er documentation https://github.com/Illumina/witty.er/issues/25.
- `--includedFilters`: witty.er parameter: Comma separated list. Only variants
  containing these filters will be considered. Empty string ('') will include all
  filters (default: '').
- `--percentDistance`: witty.er parameter: Maximum allowed distance between truth and
  query boundaries as fraction of SV length (default: 0.3).
- `--bpDistance`: witty.er parameter: Maximum allowed distance between truth and query
  boundaries in base pairs (default: 5000).
- `--spurious_variants_vcf`: VCF file containing spurious variants to exclude.
- `--collapse`: Collapse option for bcftools isec (default: `none`).
- `--skip_raw`: Skip raw analysis (only available when `spurious_variants_vcf` is
  provided).
- `--concordance_tp`: Method for defining TP in concordance calculation. Available
  options: `truth` (use truth set's TP count), `query` (use query set's TP count), `min`
  (use minimum of truth and query TP counts, default).
- `--ci_method`: Confidence interval method (default: `wilson`) Options:
  `agresti_coull`, `beta`, `binom_test`, `jeffreys`, `normal`, `wilson`.
- `--ci_level`: Confidence level for confidence intervals (default: 0.95).
- `--include_all_data_csv`: Option to output compiled csv for data wrangling/plotting
  (default: false).

**Official Parameter References:**

- [hap.py parameters](https://github.com/Illumina/hap.py/blob/master/doc/happy.md#command-line-options)
- [som.py parameters](https://github.com/Illumina/hap.py/blob/master/doc/sompy.md)
- [Truvari parameters](https://github.com/acenglish/truvari/wiki)
- [witty.er parameters](https://github.com/Illumina/witty.er#parameters)

### VCF Comparison Engine Selection Guidelines

1. **Use hap.py when:**

   - Your analysis requires strict matching of variant positions and alleles
   - You are working with small variants (SNPs, indels \<50bp)
   - Your reference genome is well-defined and available

2. **Use som.py when:**

   - You are analyzing somatic variants (e.g. tumor-normal pairs)
   - You need to normalize variant representations before comparison

3. **Use Truvari when:**

   - You are analyzing structural variants or large indels (>50bp)
   - You are benchmarking variants across different pipelines or callers where
     representation-aware matching is beneficial
   - You need sequence similarity metrics between matched variants
   - You want fine-tunable matching thresholds for breakpoint distance, size similarity,
     and sequence similarity

   **Note**: Truvari has specific VCF requirements:

   - The length attribute in VCF contig header lines must be present, for example:
     ```
     ##fileformat=VCFv4.2
     ##contig=<ID=chr1,length=248956422>
     ##contig=<ID=chr2,length=242193529>
     ```
   - A valid `SVLEN` or `END` INFO field must be present for variants to be processed
     and included in summary counts

4. **Use witty.er when:**

   - You are analyzing structural variants or large indels (>50bp)
   - You prefer a straightforward, breakpoint-based comparison approach
   - You want explicit per-SVTYPE evaluation metrics
   - You need size-stratified benchmarking metrics

   **Note**: witty.er has specific VCF requirements:

   - Currently lacks support for VCF v4.4+
   - The `SVTYPE` INFO field is required for all variants
   - CNVs must include a `CN` sample tag to be processed

**Key Differences:**

| Feature            | hap.py                        | som.py                        | Truvari                                             | witty.er                   |
| ------------------ | ----------------------------- | ----------------------------- | --------------------------------------------------- | -------------------------- |
| Variant Size       | Small variants (SNPs, indels) | Small variants (SNPs, indels) | Large variants (SVs, CNVs)                          | Large variants (SVs, CNVs) |
| Matching Precision | Exact position/allele         | Normalized representation     | Representation tolerant                             | Breakpoint tolerant        |
| Speed              | Slower for small variants     | Faster than hap.py            | Moderate for large variants depending on thresholds | Faster than Truvari        |
| Scalability        | Medium                        | Medium                        | Medium                                              | High                       |
| Filtering          | Basic                         | Basic                         | Advanced by sequence/size/type                      | Advanced by size/type      |
| Reference Genome   | Required                      | Optional                      | Optional for `bench`, required for `refine`         | Optional                   |
| Best Use Case      | Small variants, germline      | Small variants, somatic       | Large variants, different representations           | Large variants, throughput |

**Note**: Although a reference genome is technically optional for som.py and Truvari
bench, this workflow requires one for both. For Truvari, it enables symbolic allele
resolution and variant matching based on sequence similarity, leading to more accurate
benchmarking results.

### Spurious Variant Filtering

The pipeline supports automatic filtering of known spurious variants using
[bcftools isec](https://samtools.github.io/bcftools/bcftools.html#isec) for curated
statistics. To utilize this feature, prepare your spurious variant VCF file following
these guidelines:

**VCF File Preparation:**

1. **File Format**: Must be a valid VCF file. Example format:

Small variants:

```
##fileformat=VCFv4.2
#CHROM	POS	ID	REF	ALT	QUAL	FILTER	INFO
chr2	47414419	.	GT	G	.	.	.
chr2	47414420	.	TA	T	.	.	.
chr2	47414420	.	TAA	T	.	.	.
chr2	47414420	.	T	G	.	.	.
```

Larger variants:

```
##fileformat=VCFv4.2
#CHROM	POS	ID	REF	ALT	QUAL	FILTER	INFO
chr17   43099821	DRAGEN:LOSS:chr17:43099822-43101081 N   <DEL>   .   .   .
```

2. **Chromosome Naming**: Ensure chromosome naming matches your reference genome
3. **Variant Representation**:
   - For SNPs: Use single base positions
   - For indels: Use precise start positions and correct REF/ALT representation
4. **Quality Control**:
   - Remove duplicate variants
   - Validate against reference genome
   - Include only high-confidence spurious calls
5. **bcftools isec**: Refer to the official
   [--collapse](https://samtools.github.io/bcftools/bcftools.html#isec) option for
   detailed guidance. Default is 'none' for identical REF and ALT alleles matching.

**Pipeline Processing Steps:**

1. Raw Variant Benchmark: Performs an initial analysis without spurious variant
   filtering. Use --skip_raw to bypass this step if only curated results are required.
2. Curated Variant Benchmark: Conducts a secondary analysis, excluding variants flagged
   as spurious in the provided VCF.

**Best Practices:**

- Maintain version control of your spurious variant VCF
- Document the source and criteria for spurious variant identification
- Update the VCF based on new findings

### Stratified hap.py Metrics

With `--stratification_tsv`, the hap.py benchmark also runs `stratify-benchmark happy`
on the raw and curated results. It writes `stratified/stratified_metrics.<label>.tsv`
under `raw` and `curated`, with TP, FP, FN, recall, precision and F1 per stratum, pooled
across samples, for SNVs and each `--indel_size_bins` bin. Overall diagnostic metrics
are unchanged. Stratified metrics are informational, not clinical performance claims.

```bash
nextflow run main.nf --workflows variant_benchmark --variant_benchmark_engine happy \
--truth_dir <truth_dir> --query_dir <query_dir> --genome_ref <genome_ref> \
--stratification_tsv <GRCh38@all/GRCh38-all-stratifications.tsv>
```

The index has one stratum per line: a name, a tab and a BED path, as in the
user-supplied
[GIAB stratifications v3.5](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/genome-stratifications/v3.5/)
(`chrY_ampliconic	XY/GRCh38_chrY_ampliconic.bed.gz`). Relative paths resolve against the
index's directory; in the workflow, every BED file must be under it. Blank and `#` lines
are skipped. Each BED file is its own stratum, so overlapping strata are reported
separately; don't sum them. BED files may be gzipped; `#`, `track` and `browser` lines
and zero-length intervals are skipped.

- **Counts** come from hap.py's annotated VCF, written with `--write-vcf` (in the
  default `--happy_options`): `TRUTH.TP` and `TRUTH.FN` from the `TRUTH` column of
  `FORMAT/BD`, `QUERY.TP` and `QUERY.FP` from `QUERY`. Missing, `UNK` and `N` decisions
  and `FORMAT/BVT` types other than `SNP` and `INDEL` are not counted; any other `BD`
  value, or a counted decision without `BVT`, is an error. An indel's size is the
  largest REF/ALT length difference among the sample's called ALT alleles, at least 1.
  Every sample must have an annotated VCF; a missing one fails the hap.py task.
- **Coordinates:** BED intervals are 0-based and half-open, so `chr1 100 200` holds VCF
  positions 101–200. A record counts for a stratum when any base from `POS` to
  `POS + len(REF) - 1` is in it, so a variant spanning a boundary counts for the region.
  An insertion counts by its padding base.
- **Metrics** have 4 decimals. Recall is `TRUTH.TP / (TRUTH.TP + TRUTH.FN)` and
  precision `QUERY.TP / (QUERY.TP + QUERY.FP)`, as in hap.py; each is `NA` when its
  denominator is 0. F1 is their harmonic mean: `NA` when either is `NA`, and 0 when both
  are 0.
- **Rows:** for stratum `*` (all calls), each stratum in index order, then
  `outside_all_strata` (calls in no stratum): `SNV *`, `INDEL *` (all sizes), then one
  `INDEL` row per bin. The `*` rows can differ from hap.py's summary, which applies its
  own filters.
- **Errors:** a missing or malformed index, BED file, bin list or hap.py VCF, or a file
  that is not a hap.py annotated VCF, stops the run with a message naming the file and
  the line or variant position where known. In the workflow, index errors name the
  task's local copy, `stratification.tsv`, with the original line numbers.

```
Stratum	Variant Type	Indel Size	TRUTH.TP	TRUTH.FN	QUERY.TP	QUERY.FP	Recall	Precision	F1
chrY_ampliconic	SNV	*	2	1	2	2	0.6667	0.5000	0.5714
chrY_ampliconic	INDEL	2-25	0	0	0	0	NA	NA	NA
```

### Variant Benchmark Output

The pipeline records reports from variant benchmark analysis engines and generates
summary tables in multiple formats, facilitating streamlined reporting:

**Directory Structure:**

For example, when `--spurious_variants_vcf` is supplied. Only the directory for the
selected engine is created.

```bash
<output_dir>/
└── <variant_benchmark_subdir>/
    ├── raw/                              # Engine reports before spurious variant filtering
    │   ├── happy/                        # hap.py reports if using happy engine
    │   │   ├── <sample>.raw.summary.csv  # hap.py statistics per sample
    │   │   ├── <sample>.raw.vcf.gz       # Variant-level calls, e.g. TP FN FP
    │   │   └── ...                       # Additional hap.py reports
    │   ├── stratified/                   # hap.py with --stratification_tsv only
    │   │   └── stratified_metrics.raw.tsv # Pooled metrics per stratum
    │   ├── sompy/                        # som.py reports if using sompy engine
    │   │   ├── <sample>.raw.stats.csv    # som.py statistics per sample
    │   │   ├── <sample>.raw.scratch_sompy/ # Scratch reports detailing TP/FN/FP calls
    │   │   └── ...
    │   ├── truvari/                      # Truvari reports if using truvari engine
    │   │   └── <sample>.raw/
    │   │       ├── summary.json          # Summary statistics
    │   │       ├── params.json           # Truvari parameters
    │   │       └── ...                   # Variant-level VCFs and additional reports
    │   └── wittyer/                      # witty.er reports if using wittyer engine
    │       └── <sample>.raw/
    │           ├── <sample>.raw.Wittyer.Stats.json # Summary statistics
    │           └── ...                   # Variant-level VCF and additional reports
    ├── curated/                          # Same layout, after spurious variant filtering,
    │   └── ...                           # with "curated" in place of "raw"
    ├── diagnostic_metrics_<engine>_raw_concordance.csv     # One CSV per metric
    ├── diagnostic_metrics_<engine>_raw_sensitivity.csv
    ├── diagnostic_metrics_<engine>_raw_precision.csv
    ├── diagnostic_metrics_<engine>_raw_f1_score.csv
    ├── diagnostic_metrics_<engine>_raw_all_data.csv        # With --include_all_data_csv
    ├── diagnostic_metrics_<engine>_curated_concordance.csv # Curated counterparts
    ├── ...
    ├── diagnostic_metrics_<engine>_combined.md   # Raw and curated metrics in Markdown
    └── diagnostic_metrics_<engine>_combined.docx # Raw and curated metrics in Word
```

Without `--spurious_variants_vcf`, only `raw` outputs are written and the reports are
named `diagnostic_metrics_<engine>_raw.md` and `.docx`. With `--skip_raw`, only
`curated` outputs are written.

Example summary in Markdown:

```bash
# Raw Sensitivity

This table summarizes the raw sensitivity of variant calls.

| Variant Type   | Variant Filter   |   True Positive |   False Negative | Sensitivity   | CI Lower   | CI Upper   |
|----------------|------------------|-----------------|------------------|---------------|------------|------------|
| INDEL          | ALL              |              31 |               15 | 67.4%         | 54.0%      | 78.8%      |
| INDEL          | PASS             |              31 |               15 | 67.4%         | 54.0%      | 78.8%      |
| SNP            | ALL              |            1340 |               25 | 98.2%         | 97.3%      | 98.8%      |
| SNP            | PASS             |            1340 |               25 | 98.2%         | 97.3%      | 98.8%      |

# Curated Sensitivity

This table summarizes the curated sensitivity of variant calls.

| Variant Type   | Variant Filter   |   True Positive |   False Negative | Sensitivity   | CI Lower   | CI Upper   |
|----------------|------------------|-----------------|------------------|---------------|------------|------------|
| INDEL          | ALL              |              29 |                0 | 100.0%        | 88.3%      | 100.0%     |
| INDEL          | PASS             |              29 |                0 | 100.0%        | 88.3%      | 100.0%     |
| SNP            | ALL              |            1337 |                0 | 100.0%        | 99.7%      | 100.0%     |
| SNP            | PASS             |            1337 |                0 | 100.0%        | 99.7%      | 100.0%     |
```

Note that som.py does not report a filter column, so the `Variant Filter` column is
always set to `NA`. Additionally, Truvari does not report per-SVTYPE metrics, thus the
`Variant Type` column is always set to `SV`.

For more details on hap.py, som.py, Truvari, and witty.er outputs:

- [hap.py output documentation](https://github.com/Illumina/hap.py?tab=readme-ov-file#happy)
- [som.py output documentation](https://github.com/Illumina/hap.py?tab=readme-ov-file#sompy)
- [Truvari output documentation](https://github.com/ACEnglish/truvari/wiki/bench#outputs)
- [witty.er output documentation](https://github.com/Illumina/witty.er?tab=readme-ov-file#outputs)

### Diagnostic Metrics Manual Curation

In some cases, manual curation of variant benchmark results is necessary, for example,
reclassifying a false negative (FN) as a true positive (TP) after investigation. Users
can run `manual-diagnostic-metric-curation` with `concordance`, `sensitivity`,
`precision` or `f1_score` on a metric CSV from the workflow output to update counts. The
tool recalculates the statistics and confidence intervals from the curated counts.

Example usage:

```bash
apptainer exec -B <data_path> <path/to/precision_toolkit.sif> \
manual-diagnostic-metric-curation sensitivity \
--input diagnostic_metrics_happy_curated_sensitivity.csv \
--curation "SNP:PASS:TP:100" "SNP:PASS:FN:50" \
--ci-method wilson \
--ci-level 0.95 \
--output-prefix final_sensitivity
```
