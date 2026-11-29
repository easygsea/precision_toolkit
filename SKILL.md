# Precision Toolkit capabilities

Clinical genomics assay development and validation. Rules live in
[`AGENTS.md`](AGENTS.md); load a skill from `.github/skills/` only when the task needs
it.

| Capability                                                       | Where                                           |
| ---------------------------------------------------------------- | ----------------------------------------------- |
| Compare truth and query VCFs (hap.py, som.py, Truvari, witty.er) | `core/parsers/`, `core/metrics/`, `workflows/`  |
| Compile DRAGEN metrics and plots                                 | `dragen/`, `render/`, `cli/`                    |
| Statistics and diagnostic metrics                                | `core/statistics/`, `core/metrics/`             |
| Run validation pipelines                                         | `main.nf` with `--workflows`, `docs/workflows/` |
| Standalone utilities                                             | `cli/`, `docs/standalone_utilities/README.md`   |

Local skills: `tdd`, `pr`, `grill-me`, `release` under `.github/skills/`.

Validate with `src/check.sh`.
