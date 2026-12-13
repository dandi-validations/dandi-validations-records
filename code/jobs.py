"""List the jobs of the Validate workflow of every Dandiset repository, for the dashboard's Status tab.

Standard library only, so the workflow runs it with the Python it already set up. Every Dandiset repository of
the organization runs its own Validate workflow on its own GitHub Actions runner, so the state of the jobs is
spread over hundreds of repositories, more than a page could ask GitHub about without a token. This script asks
for all of them and writes what it found to one file, `jobs.json`, which the page reads instead:

- `checked_at`: when the repositories were listed (UTC).
- `repositories`: how many Dandiset repositories the organization has.
- `unchecked`: the repositories whose runs could not be listed this time, which keep those found before.
- `jobs`: one object per run of every repository, ever, newest first, with the fields of `JOB_FIELDS` (see
  docs/jobs.md).

Each repository's runs are listed with the ETag of its last listing, which `etags.json` keeps. GitHub answers
304, which does not count against the token's rate limit, for a repository whose runs have not changed, and its
runs are then taken from the previous `jobs.json`. A run's own job is asked for once it has started, and again
once it has completed, for when it started and ended on its runner and the step that failed, if one did. The
jobs are read newest first for at most `--job-minutes`, so that a check with many to read (the first of all)
ends in good time, and the next check reads the rest.

Usage: `python3 code/jobs.py --output <directory> [--previous <directory>] [--job-minutes 20]`, with the token
in `GITHUB_TOKEN`. `--previous` is the directory of the last `jobs.json` and `etags.json`, if there are any.
"""

import argparse
import datetime
import http.client
import json
import os
import pathlib
import re
import sys
import time
import typing

ORGANIZATION = "dandi-validations"
WORKFLOW = "validate.yml"
API_HOST = "api.github.com"
#: The repositories of the organization that hold a Dandiset's capsules, named by its six-digit identifier.
DANDISET_REPOSITORY = re.compile(r"\d{6}")
#: How many runs a page of a repository's listing holds, GitHub's most.
RUNS_PER_PAGE = 100
#: The least time between two requests, to stay under GitHub's secondary rate limit of 900 requests a minute.
REQUEST_INTERVAL = 0.08
#: Bumped when the meaning of what `etags.json` caches changes, so that every repository is listed afresh.
STATE_VERSION = 2
#: The run statuses whose job has not started on a runner yet.
NOT_STARTED = {"queued", "requested", "waiting", "pending"}
JOB_FIELDS = (
    "dandiset_id",
    "run_id",
    "run_number",
    "run_attempt",
    "event",
    "status",
    "conclusion",
    "created_at",
    "started_at",
    "completed_at",
    "updated_at",
    "failed_step",
    "job_status",
)


class RateLimited(RuntimeError):
    """Signal that GitHub refuses more requests for now."""


class GitHub:
    """Read GitHub's REST API over one kept-alive connection, one request at a time."""

    def __init__(self, token: str | None, /) -> None:
        self.headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"{ORGANIZATION}-records-jobs",
        }
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self.connection: http.client.HTTPSConnection | None = None
        self.last_request = 0.0
        self.requests = 0

    def _send(self, *, path: str, headers: dict) -> tuple[int, dict, bytes]:
        if self.connection is None:
            self.connection = http.client.HTTPSConnection(API_HOST, timeout=60)
        self.connection.request("GET", path, headers=headers)
        response = self.connection.getresponse()
        body = response.read()
        return response.status, {name.lower(): value for name, value in response.getheaders()}, body

    def get(self, *, path: str, etag: str | None = None) -> tuple[int, dict, bytes]:
        """Answer a GET: its status, its headers (lowercased) and its body. Raise `RateLimited` when limited."""
        headers = dict(self.headers)
        if etag:
            headers["If-None-Match"] = etag
        attempts = 3
        for attempt in range(attempts):
            wait = self.last_request + REQUEST_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.last_request = time.monotonic()
            self.requests += 1
            try:
                status, response_headers, body = self._send(path=path, headers=headers)
            except http.client.HTTPException, OSError:
                if self.connection is not None:
                    self.connection.close()
                self.connection = None
                if attempt == attempts - 1:
                    raise
                time.sleep(2**attempt)
                continue
            limited = response_headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response_headers
            if status in (403, 429) and (limited or b"rate limit" in body.lower()):
                raise RateLimited(f"GitHub rate-limited {path} ({status}).")
            if status >= 500 and attempt < attempts - 1:
                time.sleep(2**attempt)
                continue
            return status, response_headers, body
        raise AssertionError("unreachable")  # pragma: no cover

    def get_json(self, path: str, /) -> typing.Any:
        status, _, body = self.get(path=path)
        if status != 200:
            raise RuntimeError(f"GitHub answered {status} to {path}.")
        return json.loads(body)


# ------------------------------------------------------------------------------------------------
# Reading GitHub
# ------------------------------------------------------------------------------------------------


def list_repositories(github: GitHub, /) -> list[str]:
    """The Dandiset repositories of the organization, sorted."""
    names = []
    page = 1
    while True:
        repositories = github.get_json(f"/orgs/{ORGANIZATION}/repos?type=public&per_page=100&page={page}")
        names += [repository["name"] for repository in repositories]
        if len(repositories) < 100:
            break
        page += 1
    return sorted(name for name in names if DANDISET_REPOSITORY.fullmatch(name))


def run_row(*, dandiset_id: str, run: dict) -> dict:
    """A run as `jobs.json` gives it, before its job is read."""
    return {
        "dandiset_id": dandiset_id,
        "run_id": run["id"],
        "run_number": run.get("run_number"),
        "run_attempt": run.get("run_attempt") or 1,
        "event": run.get("event"),
        "status": run.get("status"),
        "conclusion": run.get("conclusion"),
        "created_at": run.get("created_at"),
        "started_at": None,
        "completed_at": None,
        "updated_at": run.get("updated_at"),
        "failed_step": None,
        "job_status": None,
    }


def needs_job(row: dict, /) -> bool:
    """Whether the run's job should be asked for: it has started since, or completed since, it was last asked."""
    if row["status"] in NOT_STARTED:
        return False
    if row["job_status"] is None:
        return True
    if row["status"] == "completed":
        return row["job_status"] != "completed"
    # A run can be in progress a moment before its job says when it started.
    return row["started_at"] is None


def failed_step(job: dict, /) -> str | None:
    """The first step of a job that did not succeed, when the job itself did not."""
    if job.get("conclusion") in (None, "success", "skipped"):
        return None
    for step in job.get("steps") or []:
        if step.get("conclusion") in ("failure", "timed_out", "cancelled"):
            return step.get("name")
    return None


def read_job(*, github: GitHub, row: dict) -> None:
    """Fills in when the run's job started and ended on its runner, and the step that failed, if one did."""
    jobs = github.get_json(f"/repos/{ORGANIZATION}/{row['dandiset_id']}/actions/runs/{row['run_id']}/jobs?per_page=10")
    found = jobs.get("jobs") or []
    if not found:
        return
    job = found[0]
    row["started_at"] = job.get("started_at")
    row["completed_at"] = job.get("completed_at")
    row["job_status"] = job.get("status")
    row["failed_step"] = failed_step(job)


# ------------------------------------------------------------------------------------------------
# The previous snapshot
# ------------------------------------------------------------------------------------------------


def read_previous(directory: pathlib.Path | None, /) -> tuple[dict, dict]:
    """The ETag and the runs of each repository at the last check, or nothing when it cannot be relied on."""
    if directory is None:
        return {}, {}
    try:
        state = json.loads((directory / "etags.json").read_text())
        snapshot = json.loads((directory / "jobs.json").read_text())
    except OSError, ValueError:
        return {}, {}
    if state.get("version") != STATE_VERSION:
        return {}, {}
    runs: dict[str, list[dict]] = {}
    for job in snapshot.get("jobs", []):
        runs.setdefault(job["dandiset_id"], []).append({field: job.get(field) for field in JOB_FIELDS})
    return dict(state.get("etags", {})), runs


# ------------------------------------------------------------------------------------------------
# Checking
# ------------------------------------------------------------------------------------------------


def list_more_runs(*, github: GitHub, path: str, first: dict) -> list[dict]:
    """Every run of a repository: those of the first page of its listing, then of each page after it."""
    runs = list(first.get("workflow_runs", []))
    page = first
    number = 1
    while len(page.get("workflow_runs", [])) == RUNS_PER_PAGE:
        number += 1
        page = github.get_json(f"{path}&page={number}")
        runs += page.get("workflow_runs", [])
    return runs


def check(
    *,
    github: GitHub,
    repositories: list[str],
    etags: dict,
    previous: dict,
    job_deadline: float,
) -> tuple[list[dict], dict, list[str]]:
    """
    List the runs of every repository, reusing the previous ones of a repository whose runs have not changed.

    Returns the runs, the ETag of each repository's listing and the repositories that could not be listed.
    Once GitHub rate-limits a request, no more are made, and every repository not yet listed keeps its runs.
    Jobs are read only until `job_deadline`, a time of `time.monotonic()`.
    """
    rows: list[dict] = []
    new_etags: dict = {}
    unchecked: list[str] = []
    limited = False
    for dandiset_id in repositories:
        before = previous.get(dandiset_id, [])
        if limited:
            unchecked.append(dandiset_id)
            rows += before
            if dandiset_id in etags:
                new_etags[dandiset_id] = etags[dandiset_id]
            continue
        path = f"/repos/{ORGANIZATION}/{dandiset_id}/actions/workflows/{WORKFLOW}/runs?per_page={RUNS_PER_PAGE}"
        try:
            status, headers, body = github.get(path=path, etag=etags.get(dandiset_id))
            # Only the first page carries an ETag: the rest are read whenever it has changed.
            runs = list_more_runs(github=github, path=path, first=json.loads(body)) if status == 200 else []
        except RateLimited as error:
            print(f"::warning::{error} The remaining repositories keep their previous runs.", file=sys.stderr)
            limited = True
            unchecked.append(dandiset_id)
            rows += before
            if dandiset_id in etags:
                new_etags[dandiset_id] = etags[dandiset_id]
            continue
        except RuntimeError as error:
            # A later page of a listing that failed: without its ETag, the next check lists it all again.
            print(f"::warning::{error} {dandiset_id} keeps its previous runs.", file=sys.stderr)
            unchecked.append(dandiset_id)
            rows += before
            continue
        if status == 304:
            rows += before
            new_etags[dandiset_id] = etags[dandiset_id]
        elif status == 200:
            known = {(row["run_id"], row["run_attempt"]): row for row in before}
            for run in runs:
                row = run_row(dandiset_id=dandiset_id, run=run)
                old = known.get((row["run_id"], row["run_attempt"]))
                if old is not None:
                    for field in ("started_at", "completed_at", "failed_step", "job_status"):
                        row[field] = old[field]
                rows.append(row)
            if "etag" in headers:
                new_etags[dandiset_id] = headers["etag"]
        elif status == 404:
            # A repository without the Validate workflow has no runs of it.
            pass
        else:
            print(f"::warning::GitHub answered {status} to {path}; keeping the previous runs.", file=sys.stderr)
            unchecked.append(dandiset_id)
            rows += before
    # The newest runs first, so that a rate limit or the deadline leaves the oldest for next time.
    rows = sorted(rows, key=order, reverse=True)
    for row in rows:
        if limited or not needs_job(row):
            continue
        if time.monotonic() > job_deadline:
            print("The time for reading jobs ran out; the remaining jobs are asked for next time.")
            break
        try:
            read_job(github=github, row=row)
        except RateLimited as error:
            print(f"::warning::{error} The remaining jobs are asked for next time.", file=sys.stderr)
            limited = True
        except (RuntimeError, OSError, http.client.HTTPException, ValueError) as error:
            print(f"::warning::The job of run {row['run_id']} could not be read ({error}).", file=sys.stderr)
    return rows, new_etags, unchecked


def order(row: dict, /) -> tuple:
    return row["created_at"] or "", row["dandiset_id"], row["run_id"]


def snapshot(*, rows: list[dict], repositories: list[str], unchecked: list[str], checked_at: str) -> dict:
    """What `jobs.json` holds: the runs newest first, after when and over what they were checked."""
    rows = sorted(rows, key=order, reverse=True)
    return {
        "checked_at": checked_at,
        "organization": ORGANIZATION,
        "workflow": WORKFLOW,
        "repositories": len(repositories),
        "unchecked": sorted(unchecked),
        "jobs": [{field: row[field] for field in JOB_FIELDS} for row in rows],
    }


def dump_snapshot(content: dict, /) -> str:
    """`jobs.json` as text: one run to a line, which keeps the file small and still readable."""
    head = {key: value for key, value in content.items() if key != "jobs"}
    lines = [f" {json.dumps(key)}: {json.dumps(value)}," for key, value in head.items()]
    jobs = ",\n".join(f"  {json.dumps(job, separators=(',', ':'))}" for job in content["jobs"])
    return "{\n" + "\n".join(lines) + '\n "jobs": [\n' + jobs + ("\n" if jobs else "") + " ]\n}\n"


def main(argv: list[str] | None = None, /) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=pathlib.Path, required=True, help="Where to write jobs.json and etags.json.")
    parser.add_argument("--previous", type=pathlib.Path, help="The directory of the last jobs.json and etags.json.")
    parser.add_argument(
        "--job-minutes", type=float, default=20, help="For how long to read jobs, at most (default 20)."
    )
    arguments = parser.parse_args(argv)

    now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
    job_deadline = time.monotonic() + 60 * arguments.job_minutes
    github = GitHub(os.environ.get("GITHUB_TOKEN"))
    etags, previous = read_previous(arguments.previous)
    repositories = list_repositories(github)
    rows, new_etags, unchecked = check(
        github=github, repositories=repositories, etags=etags, previous=previous, job_deadline=job_deadline
    )

    arguments.output.mkdir(parents=True, exist_ok=True)
    checked_at = now.isoformat().replace("+00:00", "Z")
    content = snapshot(
        rows=rows,
        repositories=repositories,
        unchecked=unchecked,
        checked_at=checked_at,
    )
    (arguments.output / "jobs.json").write_text(dump_snapshot(content))
    state = {"version": STATE_VERSION, "etags": new_etags}
    (arguments.output / "etags.json").write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
    print(
        f"{len(content['jobs'])} runs of {len(repositories)} repositories, {len(unchecked)} unchecked, "
        f"in {github.requests} requests."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
