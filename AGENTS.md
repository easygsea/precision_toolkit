# AGENTS.md

Precision Toolkit: clinical genomics assay development and validation tools. Set up with
`uv sync --locked --group dev && uv run pre-commit install` and
`git config core.commentChar ';'`. Run Python through `uv run`.

While iterating, run `uv run pytest <file-or-node-id> --no-cov -qq -x --tb=short` for
affected tests. Run `src/check.sh` once on the final changes. Report the summary and
actionable failures or skips.

Use the [create-pr skill](.agents/skills/create-pr/SKILL.md) for PRs.
