<p align="center">
  <img src="https://raw.githubusercontent.com/dandi-validations/dandi-validations/main/branding/dandi-validations-logo.svg" width="160" alt="DANDI Validations logo"/>
</p>

<h1 align="center">DANDI Validations (Records)</h1>

<p align="center">
  <a href="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/collect_records.yml"><img alt="Collect records" src="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/collect_records.yml/badge.svg"></a>
  <a href="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/watch_jobs.yml"><img alt="Watch jobs" src="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/watch_jobs.yml/badge.svg"></a>
  <a href="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/daily_link_checker.yml"><img alt="Daily link checker" src="https://github.com/dandi-validations/dandi-validations-records/actions/workflows/daily_link_checker.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-yellow.svg"></a>
</p>

The records of [DANDI Validations](https://github.com/dandi-validations/dandi-validations), a table of every validation capsule of every Dandiset repository of the [dandi-validations](https://github.com/dandi-validations) organization.

![Summary of the DANDI Validations records](https://raw.githubusercontent.com/dandi-validations/dandi-validations-records/summary/summary.svg)

Download the summary from [`summary.tsv`](https://raw.githubusercontent.com/dandi-validations/dandi-validations-records/summary/summary.tsv), or gzipped from [`summary.tsv.gz`](https://raw.githubusercontent.com/dandi-validations/dandi-validations-records/summary/summary.tsv.gz), whose columns are described in [`docs/summary.md`](docs/summary.md).

The records produced by each `dandi-validation` image are on the branch named exactly by its tag, (e.g. `d0.82.0s0.14.0n0.7.2p4.2.0h6.2.0b3.0.2v0.12.0`):

- `capsules.tsv` has one row per Dandiset validated with that image.
  Each row gives the capsule's status (pending, stalled, failed or successful), its inputs, the image's digest, the run's resource usage, its counts of results by severity, and the SHA-256 of its results.
- `capsules.json` describes those columns, BIDS-style.
- `capsule_issues.jsonl` has one line per successful capsule, with the issues in its results.
- `common_issues.tsv` has one row per issue over those capsules, with how many Dandisets, results and files have it.
  It is sorted by how many Dandisets have each issue, so its first rows are the most common issues.
  [`docs/common_issues.md`](docs/common_issues.md) describes how issues are counted.
- `common_issues.json` describes its columns.
- `capsules.tsv.gz`, `capsule_issues.jsonl.gz` and `common_issues.tsv.gz` are the same files gzipped, which raw.githubusercontent.com serves as they are.
- `manifest.json` lists those three files with the SHA-256 of each, so that a reader can tell which have changed since it last read them.
  [`docs/manifest.md`](docs/manifest.md) describes it.

The `jobs` branch holds [`jobs.json`](https://raw.githubusercontent.com/dandi-validations/dandi-validations-records/jobs/jobs.json), every run there has been of the Validate workflow of every Dandiset repository, queued, running or done, which the dashboard's Status tab reads.
[`docs/jobs.md`](docs/jobs.md) describes its fields.

`main` holds the **Collect records** workflow, which updates the records' branches every 6 hours, or manually on demand, [`code/common_issues.py`](code/common_issues.py), which counts the issues, [`code/manifest.py`](code/manifest.py), which gzips the records and lists them in the manifest, and [`code/summary.py`](code/summary.py), which draws the summary.
A repository or capsule that cannot be cloned or read is left out of the records, which are updated all the same, and the run then fails, naming each one.
It also holds the **Watch jobs** workflow, which updates the `jobs` branch every 6 hours with [`code/jobs.py`](code/jobs.py).
