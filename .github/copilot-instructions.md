# Copilot instructions

Follow [`AGENTS.md`](../AGENTS.md) at the repository root; it is the source of truth for
layout, commands, and CI rules. Load task-specific guidance lazily from
`.github/skills/*/SKILL.md`, and never use remote skill discovery.

Essentials:

- Run everything through `uv run`. Validate with `src/check.sh` (`--quick` for lint,
  types, and unit tests). Workflow tests run in the `workflow-tests` PR check (see
  AGENTS.md, Testing gotchas).
- No comments in Python or shell files under `src/` and `tests/`. No `# noqa`, no bare
  `# ty: ignore`.
- No magic numbers in `src/`; put them in `core/constants.py`.
- Keep CLIs thin under `src/precision_toolkit/cli/`, with logic in library modules
  covered by unit tests.
- Commit subjects begin with `#<issue>` or `CDI-<n>`, and branches use the numeric issue
  number or `CDI-<n>` as their identifier. Use one existing identifier; never invent
  one.
- Do not edit `tests_data/` or `tests/standalone/data/`, regenerate PNG checksums, or
  run `deployment/bamboo/` scripts.
- Ask before changing dependencies, the container, CI scripts, or metric definitions.
  Updating the `container` tag in `nextflow.config` as part of a version bump is allowed
  without asking (see the `release` skill).
