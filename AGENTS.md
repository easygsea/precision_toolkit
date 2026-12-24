# AGENTS.md

Precision Toolkit: clinical genomics assay development and validation tools. Set up with
`uv sync --locked --group dev && uv run pre-commit install` and
`git config core.commentChar ';'`. Run Python through `uv run`.

Name branches `(bugfix|feature|hotfix|improvement)/brief_description`.

For each PR, use the version specified in the issue. It must exceed the PR base version.
If unspecified, keep an existing higher version or bump the base patch by one. Sync
`pyproject.toml`, `uv.lock`, `nextflow.config` and `README.md`. Add a new entry in
`CHANGELOG.md` under that version.

While iterating, run `uv run pytest <file-or-node-id> --no-cov -qq -x --tb=short` for
affected tests. Run `src/check.sh` once on the final changes. Report the summary and
actionable failures or skips.

Use the [create-pr skill](.agents/skills/create-pr/SKILL.md) for PRs.
