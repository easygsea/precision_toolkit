# Verified deployment

Use Linux x86-64, Bash, GNU tools, curl, Python 3.13, uv 0.13.5 and the
[workflow dependencies](../README.md#dependencies). Allow GitHub, GHCR, OSV and package
downloads. Trust the publisher. Use one unprivileged writer, shared paths, flock and
atomic rename. Install `deploy.py` and [example.env](example.env) in `/opt/deploy`. Set
an absolute root without spaces. For standalone or repository-free Bamboo SSH tasks,
prefix commands with `cd /opt/deploy && . ./example.env &&`.

- Hourly (cron `17 * * * *`) run `python3.13 deploy.py install` for the highest verified
  stable release. Append X.Y.Z to pin a version.
- Administrators manually run `python3.13 deploy.py activate '${bamboo.VERSION}'`.
  Validate X.Y.Z before substitution. Use a literal locally. Retain versions and
  reactivate the previous target for offline rollback.

## Staging and migration

1. Repeat installation in isolation. Check digests, permissions, locks and unchanged
   production. Drain jobs, back up physical `main/` and rename to unused `main.legacy`.
   If activation fails remove only the new link and restore the backup.
2. Switch versions and roll back. Each time in scratch, set
   `r=$(readlink -f "$DEPLOYMENT_ROOT/precision_toolkit/main")`. Test
   `"$r/.venv/bin/manual-diagnostic-metric-curation" --help` and
   `nextflow run "$r/main.nf"` with approved test inputs. Record SIF paths and results.
   Investigate baseline differences before production.
3. Check locks, disk, rate limits and dependencies on failure. Preserve conflicts.
