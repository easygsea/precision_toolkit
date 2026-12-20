# Verified deployment

Use Linux x86-64, Bash, GNU tools, curl, Python 3.13, uv 0.13.5 and the
[workflow dependencies](../README.md#dependencies). Allow GitHub, GHCR, OSV and package
downloads, and trust the publisher. Use one unprivileged writer, shared paths, flock and
atomic rename. The default repository is `easygsea/precision_toolkit`.

## Bamboo plan

Run one build at a time, triggered daily at 01:00 in Bamboo's time zone, without a
linked repository or environment file. Set these plan variables:

- `HOST`, `USER` and `PASSWORD` (a secret) for SSH. The host needs Bash, curl, Git and
  jq.
- `DEPLOYMENT_ROOT`: an existing writable host directory with no spaces in its absolute
  path, such as `/srv/releases`.
- `PYTHON_EXECUTABLE`: absolute path to Python 3.13 on the host.
- `SCRIPT_VERSION`: trusted GitHub tag for the script, as X.Y.Z without `v`. Only
  administrators may change it.

Add one **SSH Task** with the settings from the `BAMBOO_CONFIG_DOC` block in
[install.sh](bamboo/install.sh), pasting the script into **SSH command**, and remove any
Script or SCP Task left from earlier plans. Each run fetches `deployment/deploy.py` and
its blob SHA from the
[GitHub Contents API](https://docs.github.com/en/rest/repos/contents) into a temporary
file under `DEPLOYMENT_ROOT`. A matching
`$DEPLOYMENT_ROOT/precision_toolkit/deploy/$SCRIPT_VERSION/deploy.py` is kept; otherwise
the verified copy replaces it atomically, and a failed check stops the job, leaving the
file intact. The script then runs `install` to fetch new releases. Older script versions
stay, and production changes only on manual activation.

## Manual activation and rollback

On the host, set `PYTHON_EXECUTABLE`, `DEPLOYMENT_ROOT` and `SCRIPT_VERSION` to the plan
values and replace X.Y.Z with an installed release. Pass the previous release to roll
back, offline.

```bash
export DEPLOYMENT_ROOT
script="$DEPLOYMENT_ROOT/precision_toolkit/deploy/$SCRIPT_VERSION/deploy.py"
"$PYTHON_EXECUTABLE" "$script" activate X.Y.Z
```

## Standalone

Only if Bamboo is disabled: copy `deployment/deploy.py` from a trusted checkout into
`/srv/releases` and add this cron job. Append X.Y.Z to `install` to pin a release.

```cron
DEPLOYMENT_ROOT=/srv/releases
0 1 * * * python3.13 "$DEPLOYMENT_ROOT/deploy.py" install
```

## Staging and migration

1. Repeat installation in isolation. Check digests, permissions, locks and unchanged
   production. Drain jobs, back up physical `main/` and rename it to unused
   `main.legacy`. If activation fails, remove only the new link and restore the backup.
2. With `DEPLOYMENT_ROOT` set in your staging shell, switch versions and roll back. Each
   time, in a writable scratch directory, set
   `r=$(readlink -f "$DEPLOYMENT_ROOT/precision_toolkit/main")`, then test
   `"$r/.venv/bin/manual-diagnostic-metric-curation" --help` and
   `nextflow run "$r/main.nf"` with approved test inputs. Record SIF paths and results,
   and investigate baseline differences before production.
3. On failure, check locks, disk, rate limits and dependencies. Preserve conflicts.
