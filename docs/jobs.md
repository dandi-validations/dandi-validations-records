# Jobs

Every Dandiset repository of the organization runs its own **Validate** workflow on its own GitHub Actions runner.
[`code/jobs.py`](../code/jobs.py) lists the runs of all of them, so that the [dashboard](https://dandi-validations.github.io/dandi-validations-dashboard/?view=status)'s Status tab can show them from one file, without asking GitHub about each repository.
The **Watch jobs** workflow runs it every 6 hours, or later when GitHub is busy.

## Branches

- `main` holds the script and the workflow that runs it.
- `jobs` holds `jobs.json` and `etags.json`.
  Every run replaces it with a single commit, so it has no history of its own.

## `jobs.json`

- `checked_at`: when the repositories were listed (UTC).
- `organization`, `workflow`: whose runs these are, `dandi-validations` and `validate.yml`.
- `repositories`: how many Dandiset repositories the organization has.
- `unchecked`: the repositories whose runs could not be listed this time, which keep the runs found before.
- `jobs`: one object per run of every repository, ever, newest first, one to a line:
  - `dandiset_id`: the Dandiset, which names its repository.
  - `run_id`, `run_number`, `run_attempt`: the run, as GitHub numbers it; its page is `https://github.com/dandi-validations/{dandiset_id}/actions/runs/{run_id}`.
  - `event`: what started it, `workflow_dispatch` for a run that the dispatch workflows or a person started.
  - `status`, `conclusion`: the run's, as GitHub gives them: `queued`, `in_progress` or `completed`, and once completed `success`, `failure`, `cancelled`, `timed_out` or another of GitHub's conclusions.
  - `created_at`: when the run was queued (UTC).
  - `started_at`, `completed_at`: when its job started and ended on its runner (UTC), or `null` until it has.
    A run's job may wait for a runner, since the organization runs only so many jobs at once, so the run time is `completed_at` less `started_at`, not less `created_at`.
  - `updated_at`: when GitHub last changed the run (UTC).
  - `failed_step`: the first step of the job that did not succeed, when the job did not, or `null`.
  - `job_status`: the status of the job when it was last read, or `null` before it was.

## `etags.json`

The ETag of each repository's last listing of runs.
The next run asks with it, and GitHub answers 304, which does not count against the token's rate limit, for a repository whose runs have not changed: its runs are then taken from the last `jobs.json`.
So each run reads in full only the repositories whose runs changed, and a run's job only once it has started and once it has completed.
Only the first page of a listing, its newest 100 runs, has an ETag: the later pages of a repository with more are read again whenever its first page has changed.
A run reads jobs for at most 20 minutes, newest first, so the first run of all, with every job to read, leaves the oldest for the runs after it.
If GitHub rate-limits the token, the repositories and jobs not yet read keep what was found before, and the next run reads them.
