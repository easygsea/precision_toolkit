# Variant Benchmark

Compare paired truth and query VCFs across samples. The workflow reports concordance,
sensitivity, precision and F1, with 95% Wilson intervals except for F1.

## Quick Start

Pair files by the sample ID before the first dot, e.g. `truth/HG002.truth.vcf.gz` and
`query/HG002.query.vcf.gz`. Plain `.vcf` also works. Only the first matching query is
used.

```bash
nextflow run main.nf --workflows variant_benchmark \
  --truth_dir truth --query_dir query \
  --variant_benchmark_engine happy --genome_ref genome.fa
```

## VCF Comparison Engine Selection Guidelines

Set `--variant_benchmark_engine` and supply `--genome_ref` unless using witty.er.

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

Engine options replace defaults. Quote the whole string, e.g.
`--happy_options="--write-vcf --write-counts --pass-only"`.

### hap.py and som.py

- `--happy_engine` defaults to `vcfeval` (PASS only, incompatible with `--all-records`).
  Alternatives include `xcmp`, `scmp-distance` and `scmp-somatic`.
- `--happy_options` defaults to `--write-vcf --write-counts`. Threads default to task
  CPUs.
- `--sompy_options` defaults to `--include-nonpass`.

### Truvari

The default `--truvari_bench_options="--refdist 5000 --chunksize 10000 --sizemax -1"`
disables the upper
[size limit](https://github.com/ACEnglish/truvari/wiki/bench#size-filtering). Variants
outside the limits are excluded. With `--sizemax -1` or `--sizemax=-1`, the workflow
warns and skips refine for
[performance reasons](https://github.com/ACEnglish/truvari/issues/287#issuecomment-3085666675).

To run refine with Truvari's default size limit, use
`--truvari_bench_options="--passonly --refdist 5000 --chunksize 10000" --enable_refine`.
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

Use `--spurious_variants_vcf spurious.vcf` for both original (`raw`) and filtered
(`curated`) results. Add `--skip_raw` for curated results only. Supply deduplicated,
high-confidence calls.
[bcftools isec](https://samtools.github.io/bcftools/bcftools.html#isec) matches
chromosome, position, REF and ALT by default (`--collapse none`). Record the VCF version
and exclusion criteria.

## Confident Regions per Sample

Pass `--confident_regions_csv` with header `sample,bed` and rows like
`HG002,HG002_benchmark_noinconsistent.bed`. Paths resolve relative to the CSV. Quote
paths containing commas. hap.py uses `-f` and marks query calls outside the BED as
`UNK`.

Both optional CSVs need one row per input sample ID. Missing, duplicate or malformed
entries stop the workflow.

## Sex per Sample

Pass `--sample_sex_csv` with header `sample,sex` and rows like `HG002,male`. Omit
`--gender` from `--happy_options`. Values are `male`, `female`, `auto` (default,
inferred from truth) and `none`. With `male`, hap.py converts haploid chrX calls such as
`1` to `1/1`.

## Stratified hap.py Metrics

Use `--stratification_tsv strata.tsv` with the
[GIAB v3.6 index](https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/genome-stratifications/v3.6/)
or a headerless TSV like this one. Separate each unique name and BED path with a tab.

```tsv
all_difficult	Union/GRCh38_alldifficultregions.bed.gz
low_mappability	Mappability/GRCh38_lowmappabilityall.bed.gz
```

BED paths resolve from the index directory. Blank lines and `#` comments are ignored.
Malformed lines, duplicate names and missing files stop the workflow. Omit
`--no-write-counts`. Regional metrics are informational and leave overall metrics
unchanged.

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

`strata_summary_<label>.xlsx` pools sample counts. Charts show errors and metric loss
(100% minus the metric) by region, indel size, homopolymer length and GC content.
Grouped loss charts require 100 truth variants. If no configured GIAB region matches,
charts use input names. Use `--skip_strata_summary` to skip the workbook. A report
failure warns and leaves the other results available.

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
