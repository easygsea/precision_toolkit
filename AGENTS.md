# AGENTS.md

Precision Toolkit is for clinical genomics assay development and validation.

## Skills

Start with `AGENTS.md` (rules) and `SKILL.md` (capabilities). Skills live only in
`.github/skills/*/SKILL.md`; load one only when the task needs it, and read only the
sections you need. Never use GitHub Agent Finder or any remote skill discovery.

## Layout

| Path                                                    | Contents                                                                                                                                          |
| ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/precision_toolkit/cli/`                            | Thin `argparse` entry points, one module per console script, each exposing `main() -> None`.                                                      |
| `src/precision_toolkit/core/`                           | Shared logic: `parsers/` (hap.py, som.py, Truvari, witty.er), `metrics/`, `statistics/`, `writers/`, `io.py`, `constants.py`, `logging_setup.py`. |
| `src/precision_toolkit/analysis/`, `render/`, `dragen/` | Domain logic and plotting called by the CLIs.                                                                                                     |
| `src/third_party/`                                      | Vendored code (Manta `convertInversions.py`). Excluded from all linting; do not reformat it.                                                      |
| `modules/<domain>/main.nf`                              | Nextflow processes.                                                                                                                               |
| `subworkflows/<name>/main.nf`, `workflows/<name>.nf`    | Composition; `main.nf` dispatches on `--workflows` and holds the `helpMessage()`.                                                                 |
| `nextflow.config`                                       | `params` defaults, profiles (`standard`, `slurm`), retry/resources, and the pinned `container`.                                                   |
| `tests/unit/`                                           | Fast pytest tests that import library code.                                                                                                       |
| `tests/ci/`                                             | pytest tests for GitHub Actions safeguards (`.github/scripts/*.jq`, branch validator, Bitbucket handoff push); need `jq` and `git`.               |
| `tests/standalone/`                                     | pytest tests that call console scripts via `subprocess`; data in `tests/standalone/data/` and `tests_data/`.                                      |
| `tests/workflow/*.yaml`                                 | `pytest-workflow` integration tests that run `nextflow run main.nf ...` and check output md5 sums.                                                |
| `docs/`                                                 | User manual: `docs/workflows/*.md`, `docs/standalone_utilities/README.md`.                                                                        |
| `deployment/bamboo/`                                    | CI/CD scripts executed by Bamboo over SSH.                                                                                                        |

## Commands

Set up once:

```bash
uv sync --locked --group dev
uv run pre-commit install
```

Run everything an agent can run locally, skipping what the host lacks:

```bash
src/check.sh          # lint, types, custom rules, unit, CI safeguard + standalone tests
src/check.sh --quick  # lint, types, custom rules, unit + CI safeguard tests only
src/check.sh --full   # also pre-commit on all files and workflow tests (needs Nextflow plus a test image, see below)
```

Targeted commands:

```bash
uv run ruff check --fix . && uv run ruff format .
uv run pytest tests/unit/test_diagnostic_metrics.py --no-cov
uv run pytest tests/standalone/ --no-cov
uv run pre-commit run --all-files
nextflow lint -format .
uv run pytest tests/workflow/test_signal_correlation.yaml --workflow-threads 1 --ga --symlink
```

Always run tests through `uv run`. Standalone tests invoke console scripts such as
`compile-dragen-metrics` by name and only find them when the virtualenv's `bin/` is on
`PATH`.

## Rules enforced by pre-commit and CI

These fail the Bamboo build. Follow them while writing code, not after.

01. **No code comments in Python or shell files under `src/` and `tests/`**
    (`.semgrep/no-comment.yaml`). Express intent with names, docstrings, and small
    functions. Only `# nosec`, `# noqa`, and `# ty: ignore[...]` markers are matched by
    the exemption, and two of those are banned separately (next rule).
02. **No suppressions.** `# noqa` is forbidden. `# ty: ignore` is only allowed with a
    specific code, e.g. `# ty: ignore[invalid-argument-type]`, and fixing the type is
    preferred. Do not add rules to `per-file-ignores` to get a change through.
03. **Ruff** with Google-style docstrings (`D`), full type annotations (`ANN`), import
    sorting (`I`), `pyupgrade` (`UP`), bugbear (`B`), simplify (`SIM`), and no magic
    numbers in `src/` (`PLR2004`; move them to `core/constants.py` or a named module
    constant). Line length 88.
04. **ty** type checking over the whole repo except `src/third_party/`.
05. **No shebangs** in Python files under `src/precision_toolkit/` and `tests/`. Python
    files are not executable. Shell scripts must have a shebang and be executable, and
    must pass `shellcheck` and `shfmt --indent 2`.
06. **bandit** on `src/`. Use `subprocess` with argument lists, never `shell=True`;
    justify unavoidable findings with `# nosec <code>` only after confirming they are
    safe.
07. **`nextflow lint -format .`** formats and lints all `.nf` and `.config` files.
08. **Branch names** (`.pre-commit/validate_branch_name.sh`):
    `feature|bugfix|improvement/<id>.<desc>`, `release/v<x.y.z>.<id>`,
    `hotfix/v<x.y.z>.<id>.<desc>`. The identifier is a GitHub issue number or `CDI-<n>`.
    Descriptions use letters, digits, `_` or `-`.
09. **Commit subjects** (`commit-message.yaml`): `#<issue> <imperative verb> <summary>`
    or `CDI-<n> <imperative verb> <summary>`, where the verb is one of the allowed list
    in that file (`add`, `fix`, `update`, `refactor`, `remove`, `support`, `test`,
    `document`, ...). Use an existing GitHub issue or CDI ticket; ask when neither is
    available and never invent an identifier.
10. **`uv.lock` must stay in sync** with `pyproject.toml` (`uv-lock` hook). After
    changing dependencies or `[project.scripts]`, run `uv lock` and commit the lockfile.
11. **Markdown formatting** (`mdformat --wrap 88 --number`): the hook rewrites every
    `.md` file except `CHANGELOG.md`, wrapping prose at 88 characters; re-stage the
    files it changes. Keep long inline code spans and raw HTML under 88 by hand, since
    mdformat does not wrap them. Tables, code blocks, headings, and front matter are
    exempt from the limit.
12. Never commit with `--no-verify`, and never weaken a hook, semgrep rule, or ruff
    selection to make a change pass.

## Conventions

- **CLI pattern.** Each console script is `src/precision_toolkit/cli/<snake_name>.py`
  with a module docstring describing usage and a `main() -> None` that parses args with
  `argparse` and delegates to library code. Register it in `[project.scripts]` with a
  kebab-case name. When a CLI logs, configure it with `setup_logging()` from
  `precision_toolkit.core.logging_setup` rather than calling `logging.basicConfig`.
- **Library code is testable without subprocesses.** Put logic in `core/`, `analysis/`,
  `render/`, or `dragen/` and unit-test it; keep the CLI thin and cover it with a
  standalone test.
- **Nextflow processes call console scripts**, not `python path/to/file.py`, so the
  container image and the package stay the single source of behavior.
- **New parameters** go in `nextflow.config` `params` with a default, in `helpMessage()`
  in `main.nf`, and in the matching `docs/workflows/*.md`.
- **Validation inputs follow naming contracts.** Truth and query VCFs are
  `<sample>.truth.vcf[.gz]` and `<sample>.query.vcf[.gz]`; samples are paired by the
  prefix before the first dot (`modules/utils/main.nf`).
- **Docs ship with code.** A new or changed CLI updates
  `docs/standalone_utilities/README.md` and the utility list in `README.md`; a workflow
  change updates `docs/workflows/`.
- **CHANGELOG.md** gets an entry under the next version for every user-visible change.
  Order entries by prefix: `Hotfix:`, `New Workflow:`, `New Standalone Utility:`,
  `Feature:`, `Improvement:`, `Bugfix:`; within a prefix, sort alphabetically
  (case-insensitive) by the text after the prefix. Insert a new entry in its sorted
  place rather than appending it. `tests/unit/test_changelog_order.py` enforces this for
  the latest version.
- **Versions** live in four places that must always agree: `version` in `pyproject.toml`
  (`1.5.0`), the `container` tag in `nextflow.config`, the pinned `README.md`
  `apptainer pull` tag, and the first `CHANGELOG.md` heading (all `v1.5.0`). A new
  CHANGELOG version heading bumps all four in the same change. Never edit `uv.lock` by
  hand; it follows the `pyproject.toml` version automatically. Load the `release` skill
  for the steps; `tests/unit/test_release_version.py` enforces the match.

## Testing gotchas

- **Plot md5 checksums are environment-specific.** Standalone and workflow tests compare
  PNG md5 sums (`tests_data/**/test_*_checksums.json`, `tests/workflow/*.yaml`). They
  reproduce inside the release container, not on an arbitrary host, because fonts and
  FreeType differ. Failures of only these PNG checks outside the container are expected.
  Do not regenerate checksums to make a host pass; regenerate them only from runs inside
  a freshly built image, and only when a plot change is intended.
- **Data md5 checksums (TSV/CSV/VCF) are not environment-specific.** If one of those
  changes, the output changed; explain why or fix the regression.
- **Workflow tests need a locally built image.** Never edit `container` in
  `nextflow.config` for a test run. Build the image as Bamboo does with
  `src/test_image.sh base && src/test_image.sh sif /abs/path/pt.sif` (needs Docker,
  Apptainer and sudo), then run `src/run_workflow_tests.sh /abs/path/pt.sif`, which
  overrides the container with `nextflow -c`. `src/check.sh --full` does the same when
  `PT_WORKFLOW_SIF` is set. The `workflow-tests` GitHub check runs this on every PR; in
  an agent session without Apptainer, rely on that check and report that workflow tests
  were not run locally.
- **Test data is fixture data.** Do not edit `tests_data/` or `tests/standalone/data/`
  to make a test pass; add new fixture files for new cases.
- `src/check.sh` reports those PNG-only mismatches as `WARN`, not `FAIL`; set
  `PT_STRICT_PLOTS=1` to fail on them.
- Some standalone tests write outputs into fixture directories (boxplot PNGs, bgzipped
  VCFs); these are git-ignored. Never commit them.
- Pytest's default `addopts` enables coverage; pass `--no-cov` for quick iterations.

## Working style for agents

- Read the relevant module, its tests, and its doc page before editing.
- Prefer the smallest change that solves the problem; match surrounding style.
- While iterating, run targeted tests and linters only; run `src/check.sh` once before
  declaring work done and report anything it skipped. It prints a step's output only
  when the step fails or warns (last 60 lines; `PT_CHECK_VERBOSE=1` shows everything).
- Never run `deployment/bamboo/` scripts, push tags, or publish images; deployment is
  manual and owned by the team.
- Ask before changing dependencies, the container, CI scripts, or metric definitions.
  Exception: updating the `container` tag in `nextflow.config` to match a version bump
  (see **Versions**) needs no approval; changing the image name, registry, or the
  `Dockerfile` still does.
