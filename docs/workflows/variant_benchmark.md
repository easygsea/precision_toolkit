# Variant Benchmark

Compare truth and query VCFs across samples. By default, the workflow reports
concordance, sensitivity, precision and F1, with 95% Wilson confidence intervals for all
metrics except F1.

## Quick Start

Place one VCF pair per sample in separate directories, for example
`truth/HG002.truth.vcf.gz` and `query/HG002.query.vcf.gz`. Uncompressed `.vcf` files
also work. The workflow takes the sample ID from the filename before the first dot and
uses only the first matching query.

```bash
nextflow run main.nf --workflows variant_benchmark \
  --truth_dir truth --query_dir query \
  --variant_benchmark_engine happy --genome_ref genome.fa
```

To select metrics, add `--diagnostic_metrics "sensitivity precision"`. To compare raw
and filtered results, add [`--spurious_variants_vcf`](#spurious-variant-filtering).

## VCF Comparison Engine Selection Guidelines

Set `--variant_benchmark_engine` to one of the following. All engines except `wittyer`
require a reference FASTA via `--genome_ref`.

| Engine                                                                                                | Use for                                                                       | Input requirements                                         |
| ----------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | ---------------------------------------------------------- |
| [`happy`](https://github.com/Illumina/hap.py/blob/master/doc/happy.md#command-line-options) (default) | Germline SNPs and small indels                                                | Reference FASTA                                            |
| [`sompy`](https://github.com/Illumina/hap.py/blob/master/doc/sompy.md)                                | Somatic small variants                                                        | Reference FASTA                                            |
| [`truvari`](https://github.com/ACEnglish/truvari/wiki)                                                | Structural variants and large indels matched by breakpoint, size and sequence | Contig lengths in the header and `SVLEN` or `END` in INFO  |
| [`wittyer`](https://github.com/Illumina/witty.er#parameters)                                          | Breakpoint matching with results by SV type and size                          | VCF before v4.4, `SVTYPE` in INFO and sample `CN` for CNVs |

## Variant Benchmark Parameters

See also [general workflow parameters](./README.md#general-workflow-parameters).

| Option                       | Default                                        | Purpose                                                                    |
| ---------------------------- | ---------------------------------------------- | -------------------------------------------------------------------------- |
| `--diagnostic_metrics`       | `"concordance sensitivity precision f1_score"` | Quoted, space-separated metric names                                       |
| `--concordance_tp`           | `min`                                          | Use the smaller true-positive count, or select `truth` or `query`          |
| `--ci_method`                | `wilson`                                       | Also accepts `agresti_coull`, `beta`, `binom_test`, `jeffreys` or `normal` |
| `--ci_level`                 | `0.95`                                         | Confidence level                                                           |
| `--variant_benchmark_subdir` | `variant_benchmark`                            | [Results directory](#variant-benchmark-output) under `--output_dir`        |
| `--include_all_data_csv`     | Off                                            | Export compiled data for plotting or analysis                              |

Engine option strings replace their defaults. Use `=` and quotes, for example
`--happy_options="--write-vcf --write-counts --pass-only"`.

### hap.py and som.py

- `--happy_engine` defaults to `vcfeval`, which evaluates PASS calls only and does not
  support `--all-records`. Alternatives are `xcmp`, `scmp-distance` and `scmp-somatic`.
- `--happy_options` defaults to `--write-vcf --write-counts`. Unless overridden,
  `--threads` uses the task's CPU count.
- hap.py also supports [confident regions](#confident-regions-per-sample),
  [sample sex](#sex-per-sample) and [stratification](#stratified-happy-metrics).
- `--sompy_options` defaults to `--include-nonpass`.

### Truvari

`--truvari_bench_options` defaults to `--refdist 5000 --chunksize 10000 --sizemax -1`.
This disables the upper
[size limit](https://github.com/ACEnglish/truvari/wiki/bench#size-filtering). Variants
outside the configured limits are excluded from counts.

To run refine after bench, use the following options with
`--variant_benchmark_engine truvari`. Omitting `--sizemax` restores Truvari's default
upper limit.

```bash
--truvari_bench_options="--passonly --refdist 5000 --chunksize 10000" \
--enable_refine
```

With `--sizemax -1` or `--sizemax=-1`, the workflow warns and skips refine due to
[performance issues](https://github.com/ACEnglish/truvari/issues/287#issuecomment-3085666675).
`--truvari_refine_options` defaults to `--use-original-vcfs`.

### witty.er

Set `--wittyer_options` directly or let the workflow build it from these parameters.

| Option              | Default                      | Meaning                                                                                               |
| ------------------- | ---------------------------- | ----------------------------------------------------------------------------------------------------- |
| `--evaluationMode`  | `CrossTypeAndSimpleCounting` | Also accepts `SimpleCounting` or [`GenotypeMatching`](https://github.com/Illumina/witty.er/issues/25) |
| `--includedFilters` | Empty (all)                  | Comma-separated filters, e.g. `PASS`                                                                  |
| `--percentDistance` | `0.3`                        | Maximum boundary distance as a fraction of SV length                                                  |
| `--bpDistance`      | `5000`                       | Maximum boundary distance in base pairs                                                               |

## Spurious Variant Filtering

Add `--spurious_variants_vcf spurious.vcf` to benchmark both the original VCFs (`raw`)
and the VCFs after excluding known spurious calls (`curated`). Add `--skip_raw` for
curated results only.

Use a deduplicated, high-confidence VCF with matching chromosome names, positions and
alleles. By default,
[bcftools isec](https://samtools.github.io/bcftools/bcftools.html#isec) requires
identical REF and ALT alleles (`--collapse none`). Record the VCF version and exclusion
criteria with your results.

## Confident Regions per Sample

For hap.py, pass `--confident_regions_csv regions.csv` to restrict scoring to each
sample's BED (`-f`). Query calls outside the BED become `UNK`. BED paths resolve
relative to the CSV. Quote paths containing commas.

```csv
sample,bed
HG002,HG002_benchmark_noinconsistent.bed
HG003,HG003_benchmark_noinconsistent.bed
```

Both sample CSVs require exactly one row per input sample. Use the sample ID from the
VCF filename. Missing, duplicate or malformed entries stop the workflow.

## Sex per Sample

Pass `--sample_sex_csv sex.csv` to set hap.py's `--gender` per sample. Omit `--gender`
from `--happy_options` when using this CSV.

```csv
sample,sex
HG002,male
HG003,female
```

Allowed values are `male`, `female`, `auto` and `none`. The default `auto` infers sex
from the truth VCF. With `male`, hap.py converts haploid chrX calls such as `1` to
`1/1`.

## Stratified hap.py Metrics

Add `--stratification_tsv strata.tsv` to run hap.py with `--stratification`. This adds
regional metrics to `<sample>.<label>.extended.csv` without changing overall metrics.
Omit `--no-write-counts`. Stratified results are informational only.

Use the
[GIAB v3.6 index](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/genome-stratifications/v3.6/)
or create a headerless TSV with a unique name and a BED or BED.gz path per line.
Separate fields with a tab. Relative paths resolve from the index directory.

```tsv
all_difficult	Union/GRCh38_alldifficultregions.bed.gz
not_in_all_difficult	Union/GRCh38_notinalldifficultregions.bed.gz
low_mappability	Mappability/GRCh38_lowmappabilityall.bed.gz
```

Blank lines and `#` comments are ignored. Malformed lines, duplicate names and missing
BED files stop the workflow before hap.py runs.

### Reading the per-sample extended CSV

- **Regions.** Subset `*` covers all calls. Empty strata have zero counts. A variant can
  count in multiple strata, so do not sum them. Deletions count where reference bases
  after the anchor overlap a region. Insertions require both flanking bases inside.
  Boundary crossings also count in `TS_boundary`.
- **Indels.** The toolkit image splits insertions (`I`), deletions (`D`) and complex
  indels (`C`) into `1_5`, `6_15`, `16_25`, `26_49` and `50_PLUS` bp bins. Complex rows
  count truth calls only because hap.py splits complex query calls into simpler
  variants.
- **Metrics.** Select `Genotype=*` and `QQ=*` for all genotypes and quality scores.
  Recall uses truth TP and FN. Precision uses query TP and FP. A zero denominator yields
  zero or blank. F1 is blank when recall and precision are both zero.

### Excel summary

`strata_summary_<label>.xlsx` includes sample sheets, a combined sheet that pools counts
before calculating metrics, and charts of errors and metric loss (100% minus the
metric). Charts cover regions, indel size, homopolymer length and GC content. Grouped
loss charts require at least 100 truth variants. If no configured GIAB region matches,
the report uses input region names.

Use `--skip_strata_summary` to skip the workbook. Report failures produce a warning and
leave the benchmark results available.

## Variant Benchmark Output

Results are under `<output_dir>/<variant_benchmark_subdir>/`. Each `<label>` is `raw` or
`curated`. Only the selected engine's directory is created.

| Path                                                  | Contents                                                                      |
| ----------------------------------------------------- | ----------------------------------------------------------------------------- |
| `<label>/happy/`                                      | Per-sample `.summary.csv`, `.extended.csv` and `.vcf.gz` with default options |
| `<label>/sompy/`                                      | Per-sample `.stats.csv` and scratch reports                                   |
| `<label>/truvari/<sample>.<label>/`                   | `summary.json`, `params.json` and variant VCFs                                |
| `<label>/wittyer/<sample>.<label>/`                   | Witty.er statistics JSON and variant VCFs                                     |
| `diagnostic_metrics_<engine>_<label>_<metric>.csv`    | One file per metric, plus `all_data` if requested                             |
| `diagnostic_metrics_<engine>_<report>.md` and `.docx` | Summary named `raw`, `curated` or `combined` when both analyses run           |
| `strata_summary_<label>.xlsx`                         | Optional stratified hap.py workbook                                           |

In metric tables, som.py reports `Variant Filter` as `NA` and Truvari groups all variant
types under `SV`.

## Diagnostic Metrics Manual Curation

To revise counts after review, run `manual-diagnostic-metric-curation` on a metric CSV.
Supply each updated count as `type:filter:metric:count`. The tool recalculates the
metric and applicable confidence intervals.

```bash
apptainer exec -B <data_path> precision_toolkit.sif \
  manual-diagnostic-metric-curation sensitivity \
  --input diagnostic_metrics_happy_curated_sensitivity.csv \
  --curation "SNP:PASS:TP:100" "SNP:PASS:FN:50" \
  --ci-method wilson --ci-level 0.95 \
  --output-prefix final_sensitivity
```
