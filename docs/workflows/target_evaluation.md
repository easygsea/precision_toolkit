# Target Evaluation

The target evaluation workflow reads BAM or CRAM alignments and, for every base in your
target regions, computes coverage and a configurable percentile of base quality (BASEQ)
and mapping quality (MAPQ). The percentile is set by `--read_fail_tolerance` (default:
the 25th, Q1). Each base passes or fails against a minimum threshold for each metric,
per library. The workflow then aggregates these results:

- Library-level, per-target: a high percentage of failed bases in a target region points
  to a library-specific, target-level issue.
- Cohort-level, per-base: a high percentage of libraries failing at the same base points
  to a systemic issue. Tracts summarize these low-performance regions for reporting.

See [Target Evaluation Scoring Explained](#target-evaluation-scoring-explained) for
details and [Target Evaluation Parameters](#target-evaluation-parameters) for the
thresholds you can tune. `--visualize` and `--normalize_coverage` help compare
libraries.

## Quick Start

Run the following command to input a mix of CRAM and BAM alignment files. Symlinks are
accepted.

*Important to provide a genome reference if inputting CRAM files.*

```bash
nextflow run main.nf \
--workflows target_evaluation \
--aligned_files '<path/to/alignment_files_dir/*.{cram,bam}>' \
--genome_ref <path/to/genome_ref> \
--targets_bed <path/to/targets_bed> \
--output_dir <path/to/output_dir> \
--visualize
```

Custom pass/fail scoring by setting three threshold parameters: coverage, BASEQ, and
MAPQ.

```bash
nextflow run main.nf \
--workflows target_evaluation \
--aligned_files '<path/to/alignment_files_dir/*.bam>' \
--targets_bed <path/to/targets_bed> \
--output_dir <path/to/output_dir> \
--coverage_threshold <min_coverage> \
--baseq_threshold <min_baseq> \
--mapq_threshold <min_mapq>
```

## Target Evaluation Manual

- [Target Evaluation Parameters](#target-evaluation-parameters)
- [Target Evaluation Output](#target-evaluation-output)
- [Target Evaluation Scoring Explained](#target-evaluation-scoring-explained)

### Target Evaluation Parameters

**Workflow Parameters**

- Please see [General Workflow Parameters](./README.md#general-workflow-parameters) for
  workflow-level parameters.

**Required Parameters:**

- `--workflows target_evaluation`: Required parameter to run target evaluation workflow.
- `--aligned_files`: Glob including BAM and/or CRAM files to be processed (eg.
  '/path/to/dir/\*'). Any other filetypes ignored. If CRAM files included, also provide
  `--genome_ref`.
- `--targets_bed`: Target regions in BED format.
- `--genome_ref`: Reference genome FASTA file. Required only for CRAM input; CRAM files
  are skipped without it.

**Optional Parameters:**

- `--target_evaluation_subdir`: Subdirectory for target evaluation results (default:
  target_evaluation).
- `--output_raw_mpileup`: Flag to output raw mpileup file.
- `--normalize_coverage`: If set, coverage across the targets bed for every sample is
  normalized and scaled to center on this value. This function is provided to improve
  comparability and adjust for variations in sequencing depth across samples if needed.
- `--normalization_method`: Controls whether the mean or median coverage per sample will
  be centered on the value specified by `normalize_coverage`. Supported options: "mean"
  (default) and "median".
- `--visualize`: Flag to generate per-target level plots for each stat.
- `--separate_plots`: Flag to separate plots for metrics when generating visualizations
  for regions failing to meet threshold.

**Fine-Tuning Parameters**

- `--cohort_percent_library_fail_threshold`: Maximum tolerable percentage of libraries
  failing at a base (default = 0.25, non-inclusive).
- `--coverage_threshold`: Minimum coverage threshold for pass (default = 25).
- `--baseq_threshold`: Minimum passing per-base BASEQ percentile score (default = 30).
- `--mapq_threshold`: Minimum passing per-base MAPQ percentile score (default = 30).
- `--read_fail_tolerance`: Percentile for both quality scores, expressed as a fraction.
  The default `0.25` selects the 25th percentile (Q1). With `0.50`, the workflow
  compares the 50th percentile of each metric with its threshold and reports the scores
  in `BASEQ_P50` and `MAPQ_P50`.
- `--target_fail_tolerance`: Maximum tolerable percentage of bases failed for
  target-level PASS per sample (default = 0.25, non-inclusive).
- `--tract_gap_tolerance`: Maximum gap tolerance between fail regions when building
  tracts (default = 2).

**Custom Metric Parameters** (optional parameters to fine-tune filtering of raw mpileup
output for each metric):

- `--min_bq_per_read.coverage_analysis`: Minimum BASEQ for read to be included in
  coverage count at each position (default = 10).
- `--min_bq_per_read.mapq_analysis`: Minimum BASEQ for read to be included in MAPQ
  analysis at each position (default = 10).
- `--min_bq_per_read.baseq_analysis`: Minimum BASEQ for read to be included in BASEQ
  analysis at each position (default = 0).
- `--min_mq_per_read.coverage_analysis`: Minimum MAPQ for read to be included in
  coverage count at each position (default = 1).
- `--min_mq_per_read.mapq_analysis`: Minimum MAPQ for read to be included in MAPQ
  analysis at each position (default = 0).
- `--min_mq_per_read.baseq_analysis`: Minimum MAPQ for read to be included in BASEQ
  analysis at each position (default = 1).

### Target Evaluation Output

**Directory Structure:**

For example, when `--output_raw_mpileup` and `--visualize` is flagged:

```bash
<output_dir>
└── <target_evaluation_subdir>
    ├── cohort_base_analysis.scored.txt # Per-base analysis of QC metrics across the cohort
    ├── cohort_qc_report.tsv # QC report for each library
    ├── common_fail_regions.bed # Bases where more than --cohort_percent_library_fail_threshold of libraries fail (default = 25%)
    ├── library_level   # Library specific per-base and per-target outputs
    │   ├── PacBio_MSH3_1_reads_GM24385_IX00001.mpileup.per_base.parsed.labelled.scored.txt
    │   ├── PacBio_MSH3_1_reads_GM24385_IX00001.mpileup.per_base.parsed.labelled.target_aggregated.scored.txt
    │   ├── WGS_HCP_MSH3_2_reads_GM24385_IX00000.mpileup.per_base.parsed.labelled.scored.txt
    │   └── WGS_HCP_MSH3_2_reads_GM24385_IX00000.mpileup.per_base.parsed.labelled.target_aggregated.scored.txt
    ├── plots           # Per-target plots (if '--visualize' enabled)
    │   ├── failure_threshold_25.0_boxplot.png  # One plot per metric with '--separate_plots'
    │   ├── plot_TARGET_P25(BASE_COV).png
    │   ├── plot_TARGET_P25(BASE_BQ_P25).png
    │   └── plot_TARGET_P25(BASE_MQ_P25).png
    ├── raw_mpileups    # Raw mpileup output per-library (if '--output_raw_mpileup' enabled)
    │   ├── PacBio_MSH3_1_reads_GM24385_IX00001.mpileup.raw.txt
    │   └── WGS_HCP_MSH3_2_reads_GM24385_IX00000.mpileup.raw.txt
    └── tracts          # Tracts built from analysis of all libraries at each base
        ├── tracts.bq_score.bed
        ├── tracts.cov_score.bed
        ├── tracts.mq_score.bed
        └── tracts.unionized.bed
```

**Example Output:**

These examples use the default tolerances. If no reads pass the filters for a quality
metric at a position, the workflow reports `-1` for that metric.

1. Per-base output (1-based positions)

```bash
#CHROM	POS	TRACT	POOL	COVERAGE_P25	BASEQ_P25	MAPQ_P25	SCORE
chr5	664	MSH3_NM_002439_EXON01_2	IX00001	1	40	60	FAIL
chr5	665	MSH3_NM_002439_EXON01_2	IX00001	1	-1	60	FAIL
```

2. Per-target output

```bash
#CHROM	POS	TRACT	POOL	TARGET_P25(BASE_COV)	TARGET_P25(BASE_BQ_P25)	TARGET_P25(BASE_MQ_P25)	LEN	NUM_BASES_FAIL	PCT_BASES_FAIL	SCORE
chr5	NA	MSH3_NM_002439_EXON01_2	IX00001	0	-1	-1	61	61	100	FAIL
```

3. Per-base aggregated across libraries

```bash
#CHROM	POS	TRACT	POOL	SAMPLES_P25(BASE_COV)	SAMPLES_P25(BASE_BQ_Q25)	SAMPLES_P25(BASE_MQ_P25)	NUM_LIB_FAIL(COV)	NUM_LIB_FAIL(BQ)	NUM_LIB_FAIL(MQ)	PCT_LIB_FAIL(COV)	PCT_LIB_FAIL(BQ)	PCT_LIB_FAIL(MQ)	COV_SCORE	BQ_SCORE	MQ_SCORE
chr5	664	MSH3_NM_002439_EXON01_2	AGGREGATE	0	-1	-1	2	1	1	100	50	50	FAIL	FAIL	FAIL
chr5	665	MSH3_NM_002439_EXON01_2	AGGREGATE	0	-1	-1	2	1	1	100	50	50	FAIL	FAIL	FAIL
```

4. Tracts bed

```bash
#chrom	start	end	name	mean_fail_centile_score
chr5	664	675	MSH3_NM_002439_EXON01_2	1.78
chr5	682	725	MSH3_NM_002439_EXON01_2	5.58
```

### Target Evaluation Scoring Explained

Scoring is conducted based on the following metrics for each file

#### A) Library-level, per-base

- `COVERAGE_P<n>` counts reads that pass the coverage filters. The suffix follows the
  read percentile, but coverage remains a count.
- `BASEQ_P<n>` and `MAPQ_P<n>` report the selected percentile of the reads that pass
  each metric’s filters. For each metric, the workflow sorts the scores and selects the
  zero-based index nearest to `read_fail_tolerance × (read count − 1)`, rounding ties
  up.

A base passes when all three values meet or exceed their respective thresholds
(`--coverage_threshold`, `--baseq_threshold` and `--mapq_threshold`).

_Overall, a `FAIL` here tells us that this base has a problem in this library. For
details about analysis fine-tuning and metrics analysis requirements, see
[custom metric parameters](#target-evaluation-parameters)._

#### B) Library-level, per-target

The `TARGET_P<n>` prefix gives the percentile across bases selected by
`--target_fail_tolerance`. Changing only `--read_fail_tolerance` to `0.50` produces
`TARGET_P25(BASE_BQ_P50)`.

- PCT_BASES_FAIL: Each target per library passes only if the percent of bases failing
  within the target's region is less than `--target_fail_tolerance`.

_Overall, a `FAIL` here suggests that there is a problem with this target in this
library. Specifically, 25% or more (default) of the bases within this target-region
failed on one or more of the 3 metrics._

#### C) Cohort-level, per-base

The `SAMPLES_P<n>` prefix gives the percentile across libraries selected by
`--cohort_percent_library_fail_threshold`. For the same example, the cohort headers are
`SAMPLES_P25(BASE_BQ_Q50)` and `SAMPLES_P25(BASE_MQ_P50)`. Both `Q50` and `P50` refer to
the 50th percentile across reads.

On a Cohort-level, we evaluate systemic issues based on the percentage of libraries
failed on each metric. The threshold for percentage of libraries failed can be
fine-tuned with `--cohort_percent_library_fail_threshold`.

- PCT_LIB_FAIL(COV): Calculated as the percent of libraries that failed on coverage on
  this base (as defined in section A). Scoring for this metric is recorded under the
  COV_SCORE heading.
- PCT_LIB_FAIL(BQ): Calculated as the percent of libraries that failed on base quality
  on this base (as defined in section A). Scoring for this metric is recorded under the
  BQ_SCORE heading.
- PCT_LIB_FAIL(MQ): Calculated as the percent of libraries that failed on mapping
  quality on this base (as defined in section A). Scoring for this metric is recorded
  under the MQ_SCORE heading.

_Overall, a `FAIL` here suggests that there is a problem with this base systemically,
causing 25% or more (default) of all libraries evaluated to fail on this base (with
metric-specific breakdown). This suggests a more generalized technical or biological
problem (eg. issues inherent to the genome itself, NGS limitations, or lab/instrument
processing)._

Note: the scoring here is used to build tracts that identify failing regions with some
gap tolerance as defined by `--tract_gap_tolerance`.
