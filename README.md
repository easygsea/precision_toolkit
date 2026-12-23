# Precision Toolkit: Clinical Genomics Assay Development & Validation

**Precision Toolkit** packages Nextflow pipelines and utilities for assay benchmarking,
sequencing quality assessment, DRAGEN output analysis and routine laboratory operations
in a reproducible Apptainer environment, supported by automated CI/CD and demo datasets.

## Continuous Integration

`pre-commit` runs quality and security checks ([Developer Setup](#developer-setup)).
[GitHub Actions](.github/workflows/README.md) tests one Apptainer image with the
standalone and Nextflow suites and publishes it on release tags. See also
[Agent-Assisted Development](docs/agent-assisted-development.md) and
[deployment](./deployment/README.md) of verified releases.

## Dependencies

- Java (>=17.0.2)
- Nextflow (>=26.10.7)
- Apptainer (>=1.3.1)

The release SIF targets Linux on amd64 (x86-64): the Dockerfile installs amd64-only
builds of `mafft`, `bedtools`, `bedops` and `d2`. The bundled tools and versions are
listed in [Containerized Tools](./docs/containerized_tools/README.md).

## Quick Start

1. Install a [release](https://github.com/easygsea/precision_toolkit/tags) with its
   container (v1.5.1+; older releases use the Quay image in that tag's README):

   ```bash
   git clone --branch v1.5.7 https://github.com/easygsea/precision_toolkit.git &&
   cd precision_toolkit &&
   apptainer pull precision_toolkit.sif oras://ghcr.io/easygsea/precision_toolkit:v1.5.7 &&
   perl -pi -e 's|oras://[^"]*|$ENV{PWD}/precision_toolkit.sif|' nextflow.config
   ```

2. Run one or more workflows from any directory, for example:

   ```bash
   nextflow run <path/to/precision_toolkit>/main.nf \
       --workflows variant_benchmark \
       --truth_dir <path/to/truth_vcfs/> \
       --query_dir <path/to/query_vcfs/> \
       --variant_benchmark_engine happy \
       --genome_ref <path/to/genome.fa> \
       --output_dir output_precision_toolkit
   ```

### Using Containerized Tools

Run a tool from the installed SIF
([apptainer exec](https://apptainer.org/docs/user/main/cli/apptainer_exec.html)):

```bash
apptainer exec -B <data_path> <path/to/precision_toolkit>/precision_toolkit.sif manual-diagnostic-metric-curation -h
```

`liftover_sv_vcf.sh` runs from source without a container.

## Demo Data

The [workflow](./tests/workflow) and [standalone](./tests/standalone) tests double as
demos on repository data, e.g. Jeffreys 99% CIs (default: Wilson, 95%) with one decimal
(default: 2):

```bash
nextflow run <path/to/precision_toolkit>/main.nf \
    --workflows variant_benchmark \
    --variant_benchmark_engine happy \
    --truth_dir <path/to/precision_toolkit>/tests_data/snv_truth_vcfs \
    --query_dir <path/to/precision_toolkit>/tests_data/snv_query_vcfs \
    --genome_ref <path/to/precision_toolkit>/tests_data/genome.fa \
    --ci_method "jeffreys" \
    --ci_level 0.99 \
    --decimals 1 \
    --output_dir tests_variant_benchmark_happy_raw_decimals1
```

## Manual

- [Workflows](./docs/workflows/README.md):
  [Signal Correlation](./docs/workflows/signal_correlation.md),
  [Target Evaluation](./docs/workflows/target_evaluation.md) and
  [Variant Benchmark](./docs/workflows/variant_benchmark.md) (concordance, sensitivity,
  precision and F1 score)
- [Standalone Utilities](./docs/standalone_utilities/README.md):
  `compile-dragen-metrics`, `convert-multi-sample-vcf`, `count-variants-by-size`,
  `generate-standardized-bed`, `jira-table`, `manual-diagnostic-metric-curation`,
  `plot-contamination-vafs`, `plot-dragen-metrics`, `fetch-pull-requests` and
  `liftover_sv_vcf.sh`
- [Containerized Tools](./docs/containerized_tools/README.md)
- [Third-Party Tools](./docs/third_party/README.md): `convert-inversions`

## Resources and High-Performance Computing

Workflows run locally with the default `standard` profile or on SLURM with
`-profile slurm`, processing samples in parallel where possible.

- Most tasks request 2 CPUs and 4 GB. Resource-intensive tasks scale per retry: 4 CPUs,
  8 GB, 4 hours; then 6 CPUs, 16 GB, 8 hours; then at least 8 CPUs, 32 GB, and 12 hours,
  subject to the configured per-task limits. With defaults, later attempts request 8
  CPUs, 32 GB, and 12 hours.
- They retry up to 5 times on exit status 104, 134, 137, 139, 140 or 143 (out of memory
  or time, or killed by the scheduler). Other failures stop the run.
- `--max_cpus` (default: 8), `--max_memory` (default: 32 GB) and `--max_hours` (default:
  12h) cap per-task CPU, memory, and time.
- On SLURM, hap.py requests the configured `--max_cpus`, `--max_memory`, and
  `--max_hours` on every attempt.
- On SLURM, the optional `--slurm_account` sets the billing account (not your login) and
  `--slurm_queue` the partition.

```bash
nextflow run main.nf -profile slurm \
    --slurm_account <account_name> \
    --slurm_queue <partition_name>
```

`nextflow log` lists past runs; `-with-report report.html` reports per-task CPU, memory
and time.

# Developer Setup

Install Git, Python (>=3.11,\<4),
[uv](https://docs.astral.sh/uv/getting-started/installation/), Java and a Nextflow
version supporting `nextflow lint` (see [Dependencies](#dependencies)). `src/check.sh`
fails without Nextflow unless you set `SKIP=nextflow-lint`. From the repository root:

```bash
uv sync --locked --group dev
uv run pre-commit install
git config core.commentChar ';'
uv run pre-commit run --all-files
```

Name branches `(feature|hotfix|improvement|copilot)/brief_description`. Start commit
subjects with `#<issue>`; `core.commentChar` stops Git from discarding them as comments.
The first run needs network access, and `uv` must support the audit and malware checks
configured in [pyproject.toml](./pyproject.toml).

Hooks and custom rules live in [.pre-commit-config.yaml](./.pre-commit-config.yaml),
[.semgrep/](./.semgrep/), [.pre-commit/](./.pre-commit/),
[commit-message.yaml](./commit-message.yaml) and Copilot's
[.github/hooks/](./.github/hooks/); CI in [.github/](./.github/).

Some hooks modify files: review, rerun and restage. If the audit hook reports a
vulnerability, update the dependency manually and rerun.

## Creating a pull request

Use `$create-pr` or `/create-pr`. To do it manually, fill out the
[PR template](.github/pull_request_template.md) in `BODY.md`, replace the example title
and run:

```bash
uv run python .github/scripts/create_pr.py BODY.md &&
  gh pr create --draft --title "Describe the change" --body-file BODY.md
```

For an existing PR, preserve reviewer edits, repeat the
[body check](.github/workflows/README.md#pr-body), run
`gh pr edit NUMBER --body-file BODY.md`, then verify the posted body, base and head SHA.

## Running Tests

From the repository root, `src/check.sh` runs pre-commit, unit, standalone and CI
safeguard tests; `--quick` skips the standalone tests. For one file or node:

```bash
uv run pytest tests/ci/test_check_script.py --no-cov -qq -x --tb=short
```

`PT_CHECK_WORKERS=0` runs CI safeguard tests serially (default: four workers),
`PT_CHECK_TAIL` sets lines shown per failed step (default: 20), `PT_CHECK_VERBOSE=1`
shows full logs and PNG mismatch names, and `PT_STRICT_PLOTS=1` fails on PNG checksum
differences outside the release image. The summary counts skipped tests and hooks
skipped via `SKIP`.

Workflow tests need Java, Nextflow and Apptainer. On Linux,
[the GitHub Actions runner](src/run_workflow_tests.sh) runs up to eight workflows in
parallel against a local image with a temporary Nextflow configuration. Limit it to one
suite with `PT_WORKFLOW_TESTS`:

```bash
src/run_workflow_tests.sh /absolute/path/to/precision_toolkit.sif
PT_WORKFLOW_TESTS=tests/workflow/test_signal_correlation.yaml \
  src/run_workflow_tests.sh /absolute/path/to/precision_toolkit.sif --workflow-threads 1
```

`src/test_image.sh` builds the image from committed source (uncommitted changes are
excluded) with Apptainer and `sudo`, and prints its path under `$RUNNER_TEMP` or
`$HOME/.cache/precision_toolkit_image`. It needs Docker only when `base/` has no image
matching the builder, `Dockerfile`, `pyproject.toml` and `uv.lock`; the toolkit's own
version is ignored for this match.

### Testing a Branch with Its Container

Run a branch with its own SIF via `-with-apptainer`, which overrides the release image
in `nextflow.config`. Download the one-day `precision_toolkit` artifact of the branch's
latest CI run from its Actions page (then unzip) or with the
[GitHub CLI](https://cli.github.com/); otherwise build it locally with
`src/test_image.sh`, which needs Apptainer, `sudo` and Docker:

```bash
gh run download <run-id> -n precision_toolkit && sif=$PWD/precision_toolkit.sif
# or: sif=$(src/test_image.sh | tail -n 1)
nextflow run main.nf -with-apptainer "$sif" --workflows variant_benchmark ...
```

# Citation

If you use Precision Toolkit in your work, please cite our abstract:

> Cheng X, Du XL, Lo TWT, Chapel ME, Dudarev A, Jaison M, Jan SC, Goktas MT, Dowhy T,
> Feijao P, Mungall KL, Yip S, Jones SJM. Precision Toolkit: a containerized framework
> for reproducible clinical genomics assay development and validation [abstract I011]. J
> Mol Diagn. 2026;28(11 Suppl):S82.
