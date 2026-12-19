# Precision Toolkit: Clinical Genomics Assay Development & Validation

**Precision Toolkit** is a containerized toolkit that integrates end-to-end pipelines
for assay benchmarking, sequencing quality assessment, DRAGEN output analysis, and
routine laboratory operations.

Nextflow orchestrates and parallelizes analytical tasks, while containerization reduces
platform dependencies and supports reproducible execution across computational
environments. A continuous integration and continuous delivery (CI/CD) framework
supports software engineering best practices through automated builds, testing, and code
quality checks.

Demonstration datasets used in CI tests also support adoption, validation, training, and
method development.

## Continuous Integration

Code quality and security checks are integrated into the development workflow through
`pre-commit`. These checks promote consistent coding practices and help identify
potential issues early.

[GitHub Actions](.github/workflows/README.md) tests the same Apptainer image across
standalone and Nextflow suites before publishing it on matching release tags.

See [Developer Setup](#developer-setup) for relevant commands and key configuration
files. For GitHub issue-driven agent work, see
[Agent-Assisted Development](docs/agent-assisted-development.md).

## Continuous Delivery

A scheduled job can install verified releases after publication. An administrator
manually selects the production version and can reactivate any retained installation.

See [deployment](./deployment/README.md) for details.

## Dependencies

The CI-tested release SIF targets Linux on amd64 (x86-64). The Dockerfile installs
amd64-only builds of `mafft`, `bedtools`, `bedops` and `d2`.

- Java (>=17.0.2)
- Nextflow (>=26.10.7)
- Apptainer (>=1.3.1)

### Containerized dependencies

These tools are preinstalled in the container and can also be used outside workflows.
See [Containerized Tools](./docs/containerized_tools/README.md) for descriptions and
upstream documentation.

- bcftools 1.21
- bedops 2.4.41
- bedtools 2.31.0
- d2 0.7.0
- hap.py 0.3.15
- htslib 1.21 (bgzip tabix)
- MAFFT 7.505-1
- Python 3.13.12
- RTG Tools 3.12.1
- samtools 1.21
- Truvari 5.4.0
- uv 0.13.5
- witty.er 0.5.2.0

## Quick Start

1. Clone the [release](https://github.com/easygsea/precision_toolkit/tags) you need:

   ```bash
   git clone --branch v1.5.5 https://github.com/easygsea/precision_toolkit.git
   ```

2. Run specific workflow(s). Example:

   ```bash
   nextflow run <path/to/precision_toolkit>/main.nf \
       --workflows variant_benchmark \
       --truth_dir <path/to/truth_vcfs/> \
       --query_dir <path/to/query_vcfs/> \
       --variant_benchmark_engine happy \
       --genome_ref <path/to/genome.fa> \
       --output_dir output_precision_toolkit
   ```

> Nextflow pulls the tested SIF anonymously from GHCR, and separate work directories can
> each cache a copy (see the
> [Nextflow docs](https://nextflow.io/docs/latest/container.html)). To share one copy,
> export `NXF_APPTAINER_CACHEDIR=/shared/nextflow_apptainer_cache` before running, or
> set `apptainer.cacheDir` in `nextflow.config`. A [deployment](deployment/README.md)
> installation already uses a local SIF.

### Using Containerized Tools

1. Download the container image:

   If you have already run a workflow, you may have a cached image (see above). Match
   your checkout tag; from v1.5.1 onward, no login is needed.

   ```bash
   apptainer pull precision_toolkit.sif oras://ghcr.io/easygsea/precision_toolkit:v1.5.5
   ```

   For older releases, use the matching Quay image from that tag’s README.

2. Run specific tools inside the container. Example:

   ```bash
   apptainer exec -B <data_path> precision_toolkit.sif manual-diagnostic-metric-curation -h
   ```

   See the
   [apptainer exec](https://apptainer.org/docs/user/main/cli/apptainer_exec.html) manual
   for details.

### Running Non-Containerized Tools

`liftover_sv_vcf.sh` runs directly from the source without a container. See
[Standalone Utilities](docs/standalone_utilities/README.md).

## Demo Data

The [workflow](./tests/workflow) and [standalone utility](./tests/standalone)
integration tests double as demos, using data in the repository.

For example, benchmark small variant calls across samples, with Jeffreys 99% confidence
intervals (default: Wilson, 95%) and one decimal place (default: 2):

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

Or manually curate sensitivity counts:

```bash
apptainer exec \
    -B <path/to/precision_toolkit> \
    precision_toolkit.sif \
    manual-diagnostic-metric-curation sensitivity \
    --input <path/to/precision_toolkit>/tests/standalone/data/sensitivity.csv \
    --curation "SNP:PASS:TP:100" "SNP:PASS:FN:50" \
    --output-prefix manually_curated_sensitivity
```

## Manual

The [manual](./docs/README.md) covers:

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
`-profile slurm`. All dependencies are packaged in one Apptainer image built from the
`Dockerfile`, and samples are processed in parallel where possible.

- Most tasks request 2 CPUs and 4 GB memory. Resource-intensive tasks scale with each
  retry: 4 CPUs, 8 GB and 4 hours, then 6 CPUs, 16 GB and 8 hours, then up to 8 CPUs, 32
  GB and 12 hours. With the `standard` profile, their time limit is 24 hours on every
  attempt.
- These tasks are retried, up to 5 times, when they exit with status 104, 134, 137, 139,
  140 or 143, which typically indicate the task ran out of memory or time or was killed
  by the scheduler. Other failures stop the run.
- `--max_cpus` (default: 16) and `--max_memory` (default: 64 GB) cap the resources of
  any task.
- On SLURM, `--slurm_account` sets the billing account (not your login), which some
  clusters require, and `--slurm_queue` sets the partition. Both are optional.

```bash
nextflow run main.nf -profile slurm \
    --slurm_account <account_name> \
    --slurm_queue <partition_name>
```

Run `nextflow log` to list past runs, and add `-with-report report.html` to a run for
per-task CPU, memory and time usage.

# Developer Setup

Install Git, Python (>=3.11,\<4),
[uv](https://docs.astral.sh/uv/getting-started/installation/), Java, and a Nextflow
version supporting `nextflow lint` on your development machine (see
[Dependencies](#dependencies)). Ensure Java and Nextflow are available to the hooks:
`src/check.sh` fails when Nextflow is missing, unless you skip the hook with
`SKIP=nextflow-lint`. From the cloned repository root, install the locked development
dependencies, enable Git hooks, and run the checks:

```bash
uv sync --locked --group dev
uv run pre-commit install
git config core.commentChar ';'
uv run pre-commit run --all-files
```

Name branches `(feature|hotfix|improvement|copilot)/brief_description`. Commit subjects
start with `#<issue>`. Setting `core.commentChar` keeps Git from discarding such a
subject as a comment when you write the message in an editor.

The first run downloads hook environments and requires network access. Use a `uv`
version that supports the audit and malware-check features configured in
[pyproject.toml](./pyproject.toml).

The setup is defined by these files:

| File                                                                                                                                                                                                   | Purpose                                                                                                                                                                                                                                                     |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [pyproject.toml](./pyproject.toml) and [uv.lock](./uv.lock)                                                                                                                                            | Define development dependencies, shared tool settings, and locked dependency versions.                                                                                                                                                                      |
| [.pre-commit-config.yaml](./.pre-commit-config.yaml)                                                                                                                                                   | Defines hook versions, stages, file filters, exclusions, and arguments. Checks cover branch names, Python linting and typing, dependency auditing and locking, Dockerfile and shell linting, structured file validation, whitespace, and security scanning. |
| [.github/hooks/](./.github/hooks/)                                                                                                                                                                     | Defines Copilot pre-tool hooks.                                                                                                                                                                                                                             |
| [.semgrep/](./.semgrep/), [.pre-commit/](./.pre-commit/), and [commit-message.yaml](./commit-message.yaml)                                                                                             | Enforce custom code-scanning, branch-naming, and commit-message rules.                                                                                                                                                                                      |
| [CI setup](.github/actions/setup-ci/action.yml), [Check workflow](.github/workflows/check.yml), [publishing](.github/scripts/publish_release.sh) and [verification](.github/scripts/verify_release.sh) | Install CI tools, run checks, publish the tested image and verify anonymous access.                                                                                                                                                                         |

Some hooks modify files. Review the changes, rerun the checks, and restage the updated
files before committing. If the audit hook reports a vulnerability, review the finding,
update the affected dependency manually, and rerun the checks.

## Creating a pull request

Use `$create-pr` or `/create-pr` to draft or open a PR.

To prepare a PR manually, fill out the [PR template](.github/pull_request_template.md)
in `BODY.md`, replace the example title, and run these commands.

```bash
uv run python .github/scripts/create_pr.py BODY.md &&
  gh pr create --draft --title "Describe the change" --body-file BODY.md
```

For an existing PR, preserve reviewer edits, repeat the
[body check](.github/workflows/README.md#pr-body) and use
`gh pr edit NUMBER --body-file BODY.md`. Verify the posted body, base and head SHA.

## Running Tests

Install the development dependencies as described above, then run the following commands
from the repository root.

Run pre-commit, unit tests, standalone utility tests, and CI safeguard tests:

```bash
src/check.sh
```

For individual edits, target a test file or a single pytest node ID. For example:

```bash
uv run pytest tests/ci/test_check_script.py --no-cov -qq -x --tb=short
```

Use `src/check.sh --quick` to skip the standalone tests. Both modes run the CI safeguard
tests with four workers. Set `PT_CHECK_WORKERS=0` to run them serially. Failed steps
show the last 20 lines by default. Set `PT_CHECK_TAIL` to change that limit or
`PT_CHECK_VERBOSE=1` to see full logs and individual PNG mismatch names.

The full check warns when only PNG checksums differ outside the release image. Set
`PT_STRICT_PLOTS=1` to treat those differences as failures. Each pytest step reports any
skipped tests. The summary counts those tests together with every hook that pre-commit
explicitly skips via `SKIP`. Hooks with no matching files do not count toward this
total.

Workflow integration tests require Java, Nextflow, and Apptainer (see
[Dependencies](#dependencies)). To run the full suite against a local image on Linux,
use the [same runner as GitHub Actions](src/run_workflow_tests.sh). It applies a
temporary Nextflow configuration and runs up to eight workflows in parallel.

```bash
src/run_workflow_tests.sh /absolute/path/to/precision_toolkit.sif
```

Run `src/test_image.sh` to build the image from committed source with Apptainer and
`sudo`. The script prints the image path under `$RUNNER_TEMP` or
`$HOME/.cache/precision_toolkit_image`. It needs Docker only when the `base/`
subdirectory has no matching image for the builder, `Dockerfile`, `pyproject.toml` and
`uv.lock`. The base cache ignores the toolkit's own version in both metadata files.
Uncommitted source changes are excluded.

To test one suite with a local build or [release SIF](#using-containerized-tools), run

```bash
PT_WORKFLOW_TESTS=tests/workflow/test_signal_correlation.yaml \
  src/run_workflow_tests.sh /absolute/path/to/precision_toolkit.sif --workflow-threads 1
```

# Citation

If you use Precision Toolkit in your work, please cite our abstract:

> Cheng X, Du XL, Lo TWT, Chapel ME, Dudarev A, Jaison M, Jan SC, Goktas MT, Dowhy T,
> Feijao P, Mungall KL, Yip S, Jones SJM. Precision Toolkit: a containerized framework
> for reproducible clinical genomics assay development and validation [abstract I011]. J
> Mol Diagn. 2026;28(11 Suppl):S82.
