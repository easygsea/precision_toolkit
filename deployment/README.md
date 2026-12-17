# Verified deployment

Use Linux x86-64, Bash, GNU tools, curl, Python 3.13, uv 0.13.5 and the
[workflow dependencies](../README.md#dependencies). Allow GitHub, GHCR, OSV and package
downloads. Trust the publisher. Use one unprivileged writer, shared paths, flock and
atomic rename. The default GitHub repository is `easygsea/precision_toolkit`.

## Bamboo plan

Set one daily trigger for 01:00 in Bamboo's time zone. Use one build at a time, without
a linked repository or environment file. Set these Bamboo variables in the plan.

- `HOST`, `USER` and `PASSWORD` configure both remote tasks. Store the password as a
  secret. Use Bash on the host and install Git and jq there.
- `DEPLOYMENT_ROOT` is an existing writable directory on the host, such as
  `/srv/releases`, with no spaces in the absolute path.
- `PYTHON_EXECUTABLE` is the absolute path to Python 3.13 on the host.
- `SCRIPT_VERSION` selects the trusted GitHub tag for the script. Use X.Y.Z without the
  leading `v`. Restrict changes to administrators.

Run these tasks in order, stopping on failure.

1. **Script Task** on the Bamboo agent. Paste [download.sh](bamboo/download.sh) as
   inline Bash, including the shebang. The agent uses curl to fetch
   `deployment/deploy.py` and its blob SHA together from the
   [GitHub Contents API](https://docs.github.com/en/rest/repos/contents).
2. **SCP Task**. Use the connection settings in [install.sh](bamboo/install.sh). Set
   **Local Path** to `deploy-${bamboo.buildNumber}.json` and **Remote Path** to
   `${bamboo.DEPLOYMENT_ROOT}`.
3. **SSH Task**. Copy the settings from the `BAMBOO_CONFIG_DOC` block in
   [install.sh](bamboo/install.sh). Paste the lines from `set -euo pipefail` onward into
   **SSH command**. The host checks the Git blob SHA of
   `$DEPLOYMENT_ROOT/precision_toolkit/deploy/$SCRIPT_VERSION/deploy.py` against
   GitHub's SHA. A match skips script installation. For a missing or damaged script, the
   task verifies a temporary copy before moving it into place atomically. A failed check
   stops the job and preserves the existing file.

Each run still fetches GitHub's response and runs the verified script with `install` to
check for new releases. Changing `SCRIPT_VERSION` keeps older scripts available.
Production stays unchanged until manual activation.

## Manual activation and rollback

On the host, set `PYTHON_EXECUTABLE`, `DEPLOYMENT_ROOT` and `SCRIPT_VERSION` to the plan
values. Replace X.Y.Z with an installed release. Run the same command with the previous
release to roll back offline.

```bash
export DEPLOYMENT_ROOT
script="$DEPLOYMENT_ROOT/precision_toolkit/deploy/$SCRIPT_VERSION/deploy.py"
"$PYTHON_EXECUTABLE" "$script" activate X.Y.Z
```

## Standalone

Use this daily cron job only if Bamboo is disabled. Copy `deployment/deploy.py` from a
trusted checkout into `/srv/releases`. Append X.Y.Z to `install` to pin a release.

```cron
DEPLOYMENT_ROOT=/srv/releases
0 1 * * * python3.13 "$DEPLOYMENT_ROOT/deploy.py" install
```

## Staging and migration

1. Repeat installation in isolation. Check digests, permissions, locks and unchanged
   production. Drain jobs, back up physical `main/` and rename to unused `main.legacy`.
   If activation fails remove only the new link and restore the backup.
2. Set `DEPLOYMENT_ROOT` in your staging shell. Switch versions and roll back. Each time
   in a writable scratch directory, set
   `r=$(readlink -f "$DEPLOYMENT_ROOT/precision_toolkit/main")`. Test
   `"$r/.venv/bin/manual-diagnostic-metric-curation" --help` and
   `nextflow run "$r/main.nf"` with approved test inputs. Record SIF paths and results.
   Investigate baseline differences before production.
3. Check locks, disk, rate limits and dependencies on failure. Preserve conflicts.
