# Precision Toolkit Update Log

## Version History

### v1.5.7 - 2026-12-20
- Feature: Add `--confident_regions_csv` to pass each sample's confident regions (e.g. GIAB noinconsistent) to hap.py `-f`.
- Feature: Add `--sample_sex_csv` to pass each sample's sex to hap.py `--gender`.
- Feature: Add `--stratification_tsv` to run hap.py with native `--stratification` for per-stratum recall, precision and F1 in each sample's `extended.csv`, such as GIAB v3.5 stratifications.
- Feature: Split hap.py's 16+ bp indel size bins at 25 and 49 bp: `16_25`, `26_49` and `50_PLUS`.
- Feature: With `--stratification_tsv`, write `strata_summary_<label>.xlsx`: per-sample and pooled metrics with loss charts. Skip with `--skip_strata_summary`; failures only warn.
- Improvement: Default `--max_cpus` to 8 instead of 16.
- Improvement: Default hap.py `--threads` to the task's CPUs instead of every core on the node.
- Improvement: Document testing a branch with a container built from it.
- Improvement: Give RTG Tools 75% of hap.py's task memory with `RTG_MEM`, so vcfeval's Java heap stays within the SLURM memory limit instead of sizing from the node's RAM.
- Improvement: Ignore the unfixed Pillow ImageMath advisory GHSA-rr9w-vmjp-9cg9 in `uv audit` until a fix is released; Precision Toolkit doesn't use ImageMath.
- Improvement: Install the code and its container together in the Quick Start.
- Improvement: On SLURM, give hap.py `--max_cpus` and `--max_memory` on every attempt.
- Improvement: Rename `summarize-diagnostic-metrics` to `summarise-diagnostic-metrics`.

---

### v1.5.6 - 2026-12-19
- Bugfix: Fix `/retry` in Copilot interviews: remove the unreachable `interview_history` tool and send earlier turns as `history` within the 32,000-character limit.

---

### v1.5.5 - 2026-12-19
- Improvement: Allow regular `git push` in the agent hook while blocking force pushes, remote deletions, push refspec or mirror configuration and hook bypasses. Give the Orchestrator access to all available session tools.
- Improvement: Clarify how `--read_fail_tolerance` selects the BASEQ and MAPQ percentile in target evaluation and update the example output headers.
- Improvement: Document branch naming, `/retry` and its rollout check. Issue `Test seams` are proposals: agents need a maintainer comment or a human in the session to confirm a seam before writing tests.
- Improvement: Drop the issue number from branch names: `(feature|hotfix|improvement|copilot)/brief_description`, without dots.
- Improvement: Prefill proposed test seams in Copilot interview drafts under `Test seams` instead of Open questions.
- Improvement: Replace the issue description with the confirmed draft on `/confirm` in a Copilot interview, keeping the original report as literal text in a collapsed section. After `/retry`, a new confirmation leaves the confirmed description unchanged, unless the earlier description update failed.
- Improvement: Resume a failed, stopped or confirmed Copilot interview with `/retry` from the reporter or a user with write access. Allow three counted retries; refused retries and retries that fail again don't count. Refuse `/retry` at 99 or more comments. Send Copilot only turns since the retry; it can read earlier ones on demand.
- Improvement: Review all documentation against the code. Correct resources and retries, engine reference requirements, option syntax, defaults, output file names, command and flag names, the DRAGEN plotting pipeline, the liftover path, the image architecture, CI triggers and broken links. Remove outdated and duplicated text.
- Bugfix: Keep the full report when a reporter quotes the interview's original-report marker. Only a collapsed section the interview wrote counts as the original report.
- Bugfix: Pass `--cohort_percent_library_fail_threshold 0.75` in the target evaluation threshold test. It passed the parameter's old name, `--base_fail_tolerance`, which Nextflow ignored, so it ran with the default.
- Bugfix: Show `plot-dragen-metrics -h` instead of crashing, and show `plot-dragen-metrics` and `generate-standardized-bed` under their own names in help output.
- Bugfix: Skip Truvari refine when `--truvari_bench_options` sets `--sizemax=-1`, as it already did for `--sizemax -1`.

---

### v1.5.4 - 2026-12-19
- Bugfix: Accept `apply_patch` edits, sent as raw patch text, in the agent hook and check every path they name.
- Bugfix: Let agents read protected files with the `str_replace_editor` view command in the agent hook.

---

### v1.5.3 - 2026-12-17
- Improvement: Run the Copilot Setup Steps workflow only on pull requests that change the setup steps and on manual dispatch, not on pushes or tags.
- Bugfix: Accept `toolArgs` as a JSON object in the agent hook, which is the form the Copilot cloud agent sends.
- Bugfix: Fetch `deploy.py` on the deployment host in the Bamboo SSH task, replacing the Script and SCP tasks. The SSH task could not find the copied file when the SCP task delivered it elsewhere.

---

### v1.5.2 - 2026-12-16
- Improvement: Require each pull request to increase the project version and add a new changelog entry. Branch names no longer need a version.
- Improvement: Reuse the base image across toolkit version bumps and cache it before building the final Apptainer image.
- Improvement: Simplify Bamboo deployment, stop build subprocesses on termination or SSH hangup and roll back interrupted version moves. Mark an installation complete only after its relocated commands pass validation.
- Improvement: Wrap Copilot interview comments on GitHub, separate numbered questions and bold draft headings.

---

### v1.5.1 - 2026-12-14
- Improvement: Publish the Apptainer SIF tested by CI to GitHub Container Registry. Nextflow and standalone users can retrieve the same versioned file anonymously.

---

### v1.5.0 - 2026-12-13
- Improvement: Add a Copilot pre-execution hook that denies destructive Git operations and changes to protected CI files, as a guardrail against agent mistakes; CODEOWNERS and branch protection enforce the boundary.
- Improvement: Add a PR Body workflow that checks the summary, door value, blast radius, risk table headers, and scores. It requires a closing issue reference outside code blocks and a separate description and summary row for each numbered risk.
- Improvement: Add an agent-assisted development workflow. Branch name now accepts GitHub issue numbers as valid identifiers.
- Improvement: Add basic skills under `.agents/skills`, owned by the code owners.
- Improvement: Describe the Truvari options and `--normalization_method` in `--help`, and remove the unused `query_files` and `debug_mode` parameters.
- Improvement: Enforce CLI, console script, Nextflow parameter documentation, and logging conventions with tests and a semgrep rule instead of agent instructions.
- Improvement: Enforce that the package version, container tag, README pull tag, and latest CHANGELOG heading agree.
- Improvement: Remove the GitHub-to-Bitbucket handoff workflow; development, review, and merges now happen on GitHub. `copilot/<name>` branch names are accepted without a strict mode.
- Improvement: Remove the scheduled GitHub Actions sync from Bitbucket to GitHub.
- Improvement: Replace most agent instructions with checks: `AGENTS.md` shrinks to setup and `src/check.sh`, and the root `SKILL.md`, Copilot instructions, and the `pr`, `tdd`, and `release` skills are removed after a blinded ablation showed no benefit.
- Improvement: Report skipped pytest cases and explicitly skipped pre-commit hooks in the `src/check.sh` summary and CI annotations.
- Improvement: Require a GitHub issue number as the only identifier in branch names and commit subjects; CDI (Jira) tickets are no longer accepted.
- Improvement: Run the `nextflow-lint` hook in `src/check.sh` even when Nextflow is missing, so the check fails instead of skipping it; skip it on purpose with `SKIP=nextflow-lint`.
- Improvement: Trim the orchestrator profile after a blinded scenario ablation: drop the stale-SHA wording, the PNG-checksum note, and the closing caveat, which showed no effect; keep the check-reading and revision-count rules, which did.
- Improvement: Upgrade pysam to 0.24.1, fixing the container build of pysam 0.23.0 that broke with Cython 3.1 and later.
- Improvement: Watch for Copilot reviews on the current PR commit even when the review history spans multiple pages.
- Improvement: Wrap Markdown prose at 88 characters and auto-format Markdown with an `mdformat` pre-commit hook (CHANGELOG.md excluded).
- Bugfix: Correct the `--include_all_data_csv` flag name in the variant benchmark manual.

---

### v1.4.3 - 2026-11-26
- Improvement: Avoid redundant path separators and use explicit publishDir arguments.
- Improvement: Replace deprecated Nextflow channel factory syntax and implicit closure parameters.
- Improvement: Upgrade the minimum required Nextflow version to 26.10.7.
- Bugfix: Convert target-evaluation tolerance parameters to numeric values before calculating percentage-based thresholds and labels.
- Bugfix: Defer dynamic `publishDir` paths and output filtering until process inputs are available.
- Bugfix: Replace legacy `workflow.onComplete` closure with `onComplete:` section.

---

### v1.4.2 - 2026-11-12
- Feature: Add `--no-failure-threshold-fallback` to keep undefined INI guideline values as `NA`.
- Feature: Add sectioned TSV output with an INI-style section header to `compile-dragen-metrics`, enabled with `--section-name`.
- Improvement: Document order of metrics in report output by `compile-dragen-metrics`.
- Improvement: Represent missing values as 'NA' rather than 'None' in report output by `compile-dragen-metrics`.
- Bugfix: Align `Threshold` and `LSL Guideline`/`USL Guideline` decimal precision with corresponding metrics in `compile-dragen-metrics` TSV and INI outputs, respectively.

---

### v1.4.1 - 2026-11-06
- Hotfix: Sync the Dockerfile with GitHub v1.3.2, fix the main-branch naming hook, align deployment dependencies with CI using `uv sync --locked`, preserve application logging handlers, handle Bamboo variable defaults safely, enable pipefail for Dockerfile RUN pipelines, stop uv audit auto upgrade, upgrade Dockerfile uv to `0.13.5`, and enforce case-insensitive no-suppression policy.

---

### v1.4.0 - 2026-11-05
- Improvement: Add Nextflow linting to Bamboo CI and fix lint errors, retry-strategy syntax, spurious-variant channels, and curated Truvari reference inputs. Extract shared VCF preparation and clean up unused-parameter warnings.
- Improvement: Centralize logger creation.
- Improvement: Enforce shebang and executable permissions in pre-commit; remove Nextflow shebangs and make Bamboo scripts executable.
- Improvement: Strengthen pre-commit and CI checks with Ruff linting, ty type checking, automated dependency auditing, security scanning, shell and file-format validation, and custom semgrep rules enforcing branch naming, commit message conventions, no noqa suppressions, and no code comments. Update code and dependencies to meet the stricter checks and expand CI/CD documentation.
- Bugfix: Clarify SLURM usage with the `-profile` option, explain the billing/project account parameter, and make the queue optional to use the cluster default.

---

### v1.3.2 - 2026-10-25
- Hotfix: Dockerfile update to .NET 10 and install runtime from MCR image instead of Debian 12 apt feed.

---

### v1.3.1 - 2026-10-23
- New Standalone Utility: Add third-party `convert-inversions` (adapted from Manta) to convert inversion breakend entries in DRAGEN SV VCF files into symbolic inversion (`<INV>`) records.
- Feature: Add `d2` into Dockerfile.
- Feature: Add minor y-axis gridlines at 0.01 intervals to plot-contamination-vafs which are off by default and have a CLI option to enable them.
- Improvement: Add containerized tools documentation and clarify amd64-only precompiled dependency installation in Dockerfile (`mafft`, `bedtools`, `bedops`, `d2`).
- Improvement: Add documentation describing third-party tools.
- Improvement: Keep Python files consistently non-executable and remove shebangs from CLI Python scripts.
- Bugfix: Fix mypy incompatible type issue in `plot_target_tracts.py`.
- Bugfix: Upgrade GitHub workflow to actions/checkout@v7 that runs on the Node.js 24 runtime.

---

### v1.3.0 - 2026-06-16
- Rename the project from Clinical Tools to Precision Toolkit (`clinical_tools` -> `precision_toolkit`).

---

### v1.2.2 - 2026-06-10
- New Standalone Utility: Add `plot-contamination-vafs` to visualize germline variant VAFs for contamination assessment.
- Improvement: Add `normalization_method` enum option for normalizing by median or mean in the `NORMALIZE_COVERAGE_TO_TARGET` process.
- Improvement: Ensure `uv.lock` is up to date with `pyproject.toml` via `uv sync --locked` in CI/CD and a `uv-lock` pre-commit hook.
- Improvement: Extract enum validation duplicated logic from `target_evaluation.nf` and `variant_benchmark.nf` to `modules/utils/main.nf`.
- Improvement: Remove main.nf filename in include paths to use module include to import modules
- Bugfix: Include `.venv` in the copy step into main when cloning to deployment.

---

### v1.2.1 - 2026-04-21
- Feature: Add per library QC report generation process to summarize base and target failures in `cohort_qc_report.tsv`.
- Feature: Add support for Truvari in variant benchmark workflow.
- Feature: Add plot to visualize per-base library fail rates, highlighting bases where the fraction of failing libraries exceeds a threshold specified by `--cohort_percent_library_fail_threshold` (default: 0.25).
- Improvement: Add `length` tag to contig header lines in lifted VCF output by `liftover_sv_vcf.sh`.
- Improvement: Add option to group and color signal correlation plots by run tag using `--color_source run` (renamed from old `--filter_source` parameter) and `--run_pattern`, as well as `--color_palette` metric to set color preferences.
- Improvement: Optimize Nextflow test execution by parallelizing workflows and symlinking input files.
- Improvement: Refactor container creation to use a cached base image.

---

### v1.2.0 - 2026-03-27
- Improvement: Move `src/bin` to `src/clinical_tool/cli`.
- Improvement: Replace Poetry with uv for managing the environment and upgrade Python to 3.13.12.
- Improvement: Retire `apptainer.def` file since Apptainer image is built from Docker image.
- Improvement: Standardize docstrings across dataclasses and functions to follow Google-style conventions.
- Improvement: Update Dockerfile to use a multi-stage build, caching the pysam compilation step.

---

### v1.1.4 - 2026-03-16
- New Standalone Utility: Added `plot-dragen-metrics` to plot backbone QC metrics in DRAGEN's `MetricsOutput.tsv`.
- Feature: Added functionality to compile a systemic fail tract (`common_fail_regions.bed`) using cohort-level base-specific fail data. Threshold can be adjusted with `--cohort_percent_library_fail_threshold` parameter (default: 0.25).
- Improvement: Added support for parsing metrics from JSON files in `compile-dragen-metrics`.
- Improvement: Enabled multiple inputs to `--analysis-dirs` (formerly `--analysis-dir`) in `compile-dragen-metrics`.
- Improvement: Updated workflow to allow direct CRAM injection into mpileup, bypassing intermediate BAM generation and reducing overhead.
- Bugfix: Fixed sorting inconsistency during plotting (now deterministic).
- Bugfix: Fixed tract generation bug causing off-by-one error (indexing concordance now aligned).

---

### v1.1.3 - 2026-01-26
- New Standalone Utility: Added `compile-dragen-metrics` to extract and format backbone QC metrics from DRAGEN output files.
- New Standalone Utility: Added `fetch-pull-requests` to fetch pull requests using a given bitbucket url, project, repo (optional), and authentication token.
- Improvement: Added arguments in `generate-standardized-bed` to optionally adjust CDS/exon boundaries and filter for genes/features of interest.
- Bugfix: Removed `# type: ignore` by updating `.pre-commit-config.yaml` to account for these types, and updated test files accordingly to pass pre-commit and testing.

---

### v1.1.2 - 2025-12-16
- Hotfix: Sorted scored metrics file prior to `bedtools merge` when generating tracts.

---

### v1.1.1 - 2025-12-10
- New Standalone Utility: Added `generate-standardized-bed` to reformat BED files in BED6+4 format into a 4-column BED file and standardize feature names.
- Feature: Introduced coverage normalization option in target evaluation workflow.
- Feature: Introduced tract building functionality to target evaluation workflow.
- Improvement: Added two arguments in `jira-table` to control float formatting and text output formatting.
- Improvement: Removed redundant slurm partition setting and removed time limit for slurm execution in `nextflow.config`.
- Improvement: Restructured target evaluation directory for ease of access when working with large datasets.
- Improvement: Reworked target evaluation workflow with more intuitive and robust scoring and analysis. Added three arguments to allow fine-tuning of fail tolerance and percentile output.
- Improvement: Set time limit for local execution in `nextflow.config`.
- Bugfix: Fixed circular dependency in resource allocation.
- Bugfix: Fixed container link in local deployment's `nextflow.config`.

---

### v1.1.0 - 2025-10-15
- New Workflow: Introduced target evaluation workflow for analyzing per-base stats across target regions.
- New Standalone Utility: Added `jira-table` to convert structured data files into a formatted JIRA table.
- New Standalone Utility: Added `liftover_sv_vcf.sh` helper.
- Feature: Added GitHub Actions to automatically sync changes from Bitbucket.
- Improvement: Refactored Bamboo plan to build images via Docker build.
- Improvement: Specified container version in `nextflow.config`.
- Improvement: Removed redundant version tracking.
- Bugfix: Cleaned up redundant text in `Dockerfile`.
- Bugfix: Fixed the deployment stage to point the container built instead of remote.
- Bugfix: Removed unused fixture in `tests/unit/test_diagnostic_metrics.py`.
- Applied GPL-3.0 license.

---

### v1.0.1 - 2025-07-12
- Feature: Added `--all-data-csv` export option for easier data wrangling and plotting.

---

### v1.0.0 - 2025-07-11
- New Workflow: Introduced variant benchmarking workflow for variant calling accuracy analysis.
- New Workflow: Introduced signal correlation workflow for comparing variant allele frequencies.
- New Standalone Utility: Included initial set of standalone utility tools: `convert-multi-sample-vcf`, `count-variants-by-size`, and `manual-diagnostic-metric-curation`.
