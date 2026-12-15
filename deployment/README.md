# Install and activate verified releases

A maintainer reviews and publishes the
[draft release](../.github/workflows/README.md#release-the-tested-sif). A scheduled
installation leaves production unchanged. Only a separate manual command switches
`main`. Keep all versions until an administrator explicitly retires them.

## Prepare a host

Use Linux x86-64, Bash, GNU core utilities, curl, Python 3.13, uv 0.13.5, Apptainer and,
for workflows, Java and Nextflow as listed in the [README](../README.md). Allow HTTPS to
GitHub and its release asset hosts, GHCR, Python package sources and OSV. The installer
uses public downloads. It trusts maintainers of the configured repository to publish
matching source and image digests. Checksums cannot authenticate a malicious publisher.
Use a dedicated unprivileged account and a shared filesystem supporting exclusive flock
locks and atomic rename. All runners need the same absolute mount path, read access and
access to the same underlying Python interpreter and libraries.

Install reviewed copies of `deploy.py` and [example.env](example.env) outside any
version directory. Administrators maintain these files separately from releases. For
example, provision `/opt/precision-deploy` and `/srv/releases` first. Grant only the
deployment account write access to the release root. Run from this directory:

```bash
install -m 0644 deploy.py /opt/precision-deploy/deploy.py
install -m 0644 example.env /opt/precision-deploy/site.env
```

Edit `site.env` to set an absolute `DEPLOYMENT_ROOT` without spaces or shell
metacharacters. The repository name must match the public GHCR package and the container
URI in the release. Set a usable PATH for noninteractive sessions.

## Install

```bash
cd /opt/precision-deploy
. ./site.env
python3.13 deploy.py install
python3.13 deploy.py install 1.5.2
```

The second command illustrates a specific published version. Omit the leading v.
Automatic selection uses the highest numeric stable vX.Y.Z tag with both uploaded
assets, ignoring drafts and prereleases. Verification failures stop installation. The
tag commit must match the manifest and git archive. Source and SIF SHA-256 must match
before extraction. Installation runs `uv sync --locked` in a relocatable environment,
pins the absolute SIF path in Nextflow and checks the Python package before and after
moving the tree. The sealed directory contains `main.nf`, `nextflow.config`, `.venv`,
`precision_toolkit.sif`, `release-manifest.json`, the remaining source and a local
integrity receipt. A matching repeat verifies the tree and leaves it untouched. Plan
disk space for staging and retained copies.

## Manual activation and rollback

```bash
cd /opt/precision-deploy
. ./site.env
python3.13 deploy.py activate 1.5.2
readlink "$DEPLOYMENT_ROOT/precision_toolkit/main"
python3.13 deploy.py activate 1.5.1
```

Both example versions must already be installed by this tool. Activation verifies the
local tree and interpreter offline and atomically replaces the relative symlink. Record
the previous target before switching. Resolve `main` once per run and launch from a
writable working directory to avoid mixing versions. Keep the previous installation and
interpreter available while jobs are running.

### One-time migration

Pause scheduling and new submissions. Back up the physical `main/`, record permissions
and drain active jobs. Install and accept the intended version alongside it. During a
maintenance window, confirm `main` is a physical directory and `main.legacy` is unused.
Rename it to `main.legacy` on the same filesystem. Activate the accepted version and
check access as a workflow user. If this fails, remove only the new symlink after
confirming its target and rename the backup to `main`. Resume submissions after
validation. The installer never migrates a physical directory.

## Scheduling and Bamboo

Create two plans without linked repositories, checkout tasks or build triggers. Use SSH
tasks with the deployment account, managed credentials and a verified host key.

- **Install** runs hourly, with the remote command
  `cd /opt/precision-deploy && . ./site.env && python3.13 deploy.py install`.
  Alternatively put the same command after `17 * * * *` in the account's crontab.
- **Activate** has no schedule or automatic dependencies. Restrict execution and version
  selection to release administrators. Supply a validated numeric X.Y.Z plan variable
  named VERSION via the manual run dialog. Allow only digits and two separating dots
  before SSH substitution. Run
  `cd /opt/precision-deploy && . ./site.env && python3.13 deploy.py activate '${bamboo.VERSION}'`.
  Select an earlier installed version for rollback.

Capture exit status and logs. Alert on nonzero status. Neither plan needs Bitbucket, a
build workspace or a Docker daemon.

## Staging acceptance and troubleshooting

1. Use an isolated root with the same mount and runtime layout as production. Install
   two published versions, repeat the newest installation and confirm production has not
   moved. Compare the manifest, tag, SIF digest and absolute container path.
2. Activate one version. From a writable scratch directory as a workflow user, set
   `release=$(readlink -f "$DEPLOYMENT_ROOT/precision_toolkit/main")`. Run
   `"$release/.venv/bin/manual-diagnostic-metric-curation" --help` and
   `"$release/.venv/bin/python" -IB -c 'import precision_toolkit'`.
3. Run a representative Nextflow workflow using the site's approved nonclinical fixture
   and `nextflow run "$release/main.nf"` with its validated parameters. Check the task
   log for the installed SIF path and compare results with the accepted baseline.
   Activate the second version, repeat and roll back to the first. Record versions,
   checksums, commands and results. Investigate any analytical difference before
   production approval.
4. Confirm concurrent actions fail while the lock is held and a physical `main` blocks
   activation. Test the migration and restore procedure on staging.

On a lock conflict wait for the active job. For download errors check GitHub rate
limits, asset visibility, outbound access and available space. For uv errors check
Python availability, OSV connectivity and package access. After an interruption inspect
hidden `.stage-*` directories only after confirming no operation is running. For a
digest, receipt or version conflict stop and investigate the release and storage.
Preserve evidence and recover a known good version before retrying. Never edit a sealed
installation in place or bypass verification.
