---
name: release
description: "Use when a change adds or edits a CHANGELOG.md version heading, bumps the package version, or prepares a release or hotfix branch."
---

# Release version bump

The version appears in four places. They must always agree, and
`tests/unit/test_release_version.py` fails the build when they don't.

| File              | Exact form for version `1.5.0`                                                                                          |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `pyproject.toml`  | `version = "1.5.0"` (no `v`)                                                                                            |
| `nextflow.config` | `container = "quay.io/easygsea/precision_toolkit:v1.5.0"`                                                               |
| `README.md`       | `apptainer pull docker://quay.io/easygsea/precision_toolkit:v1.5.0` (the pinned example, not the untagged "latest" one) |
| `CHANGELOG.md`    | `### v1.5.0 - <YYYY-MM-DD>` as the first version heading                                                                |

Never edit `uv.lock` by hand. Its project version follows `pyproject.toml`
automatically; commit the `uv.lock` change it produces alongside the bump.

## Choosing the version

1. Take it from the branch name: `hotfix/v<x.y.z>.<id>.<desc>` or
   `release/v<x.y.z>.<id>`.
2. Otherwise use the version in the issue or ticket.
3. Otherwise stop and ask. Never pick a version yourself.

If `CHANGELOG.md` already has a heading for the target version, add entries under it; do
not create a second heading. Add a new heading only when the target version is newer
than the current `pyproject.toml` version, and bump all four places in the same change.

## Release date

Propose the date when the PR is low risk: in the `pr` skill's assessment, **Door** is
two-way and the maximum revalidation/reverification required is None. Then write today's
date (`### v1.5.0 - 2026-11-28`) and list it under **Merge Danger** in the PR body as
"Proposed release date: YYYY-MM-DD, confirm or change before merge."

Otherwise leave the year alone (`### v1.5.0 - 2026`) and ask a human for the date. A
human always confirms the final date; the agent only proposes it.

## Check

```bash
uv run pytest tests/unit/test_release_version.py --no-cov
```

Updating the `container` tag in `nextflow.config` as part of this bump needs no
approval. Change only the tag after the colon; changing the image name, registry, or
`Dockerfile` still needs approval. The tag only names the image. Building and publishing
it is manual and owned by the team; do not do either.
