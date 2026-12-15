"""Count the issues that the capsules of each capsule tag found, keeping what each capsule found as state.

Standard library only, so the workflow runs it with the Python it already set up. It works in two layers, for every
`capsules.tsv` under `--records`, as `dandi-validations collect --tags` writes them, one per capsule tag:

1. `capsule_issues.jsonl`, the state: one line per successful capsule, with the `created_at` of the run it was read
   from and the issues in that run's results. A capsule's results, its `derivatives/validation.jsonl`, are read from
   its branch of its Dandiset repository on GitHub only when the state from `--previous` has no line for it with the
   same `created_at`, or one counted by other rules. Every other line is kept as it was. They are read gzipped, from
   `derivatives/validation.jsonl.gz`, when `capsules.tsv` says the capsule holds that copy, which a capsule whose
   results exceed GitHub's 100 MiB limit for a file holds alone.
2. `common_issues.tsv`, with `common_issues.json` to describe its columns: one row per issue over every line of the
   state, the issues in the most Dandisets first.

Both are written beside the capsule table, which the Collect records workflow then commits to the tag's branch.
`--previous` is where that workflow checked out those branches, one directory per tag, as the last run left them.

An issue is a result's ID, grouped so that one issue is counted once wherever it is:

- pynwb names the object of each issue in its ID, as in
  `pynwb.VectorIndex/description (units/spike_times_index): argument missing`. The object is dropped, which leaves
  `pynwb.VectorIndex/description: argument missing`.
- Some of its messages also quote the data that the file holds there, after `got non-array data`. That is dropped too.

Each line of the state keeps the number of results of every full ID, so the table can be grouped by other rules
without reading the results again. Results of severity INFO record what a validation did, such as streaming a file,
rather than a problem, so they are not issues.

Usage: `python3 code/common_issues.py --records <directory> [--previous <directory>]`.
"""

import argparse
import collections
import concurrent.futures
import csv
import gzip
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

ORGANIZATION = "dandi-validations"
RAW = "https://raw.githubusercontent.com"
STATE = "capsule_issues.jsonl"
GZIP_SUFFIX = ".gz"
#: Names the rules a line of the state was counted by. Change it when they change, and every capsule is read again.
COUNTED_BY = "issues-1"
#: The capsule tag at the end of a capsule's directory name, `pipeline-{pipeline}_tag-{capsule tag}`, which is also
#: the name of the capsule's branch.
CAPSULE_TAG = re.compile(r"_tag-(?P<capsule_tag>[A-Za-z0-9_.+-]+)$")
ISSUE_SEVERITIES = ("CRITICAL", "ERROR", "WARNING", "HINT")
#: pynwb names the object in each of its IDs.
PYNWB_OBJECT = re.compile(r"^(?P<type>pynwb\.\S+) \([^()]*\): (?P<message>.*)$")
#: Some of its messages also quote what the file holds there.
QUOTED_DATA = re.compile(r"(?P<found>got non-array data) '.*'$")
EXAMPLE_DANDISETS = 5
#: How many results files are read at once.
WORKERS = 8
#: Seconds to wait before each retry of a request that GitHub failed to answer.
RETRY_DELAYS = (5, 20, 60)

COLUMNS = {
    "issue": "The issue: its ID, less the object and the data that pynwb names in its IDs.",
    "severity": (
        "The severity of its results, as `dandi validate` reports it: CRITICAL, ERROR, WARNING or HINT. "
        "Results of severity INFO, which record what the validation did, are not issues."
    ),
    "validator": "The validator that reported it.",
    "standard": "The standard it was reported against.",
    "dandisets": "Number of Dandisets with at least one result of it.",
    "share_of_dandisets": f"Fraction of the Dandisets in {STATE}, those whose successful capsule was read, with it.",
    "results": "Number of its results.",
    "files": "Number of files with at least one result of it.",
    "ids": "Number of distinct IDs of its results.",
    "example_id": "The ID with the most results.",
    "example_dandisets": "Up to five of the Dandisets with the most results of it, separated by commas.",
}


# ------------------------------------------------------------------------------------------------
# Reading the results of a capsule
# ------------------------------------------------------------------------------------------------


def issue_name(issue_id: str, /) -> str:
    """The issue that a result's ID reports, without the object and the data that pynwb names in it."""
    match = PYNWB_OBJECT.match(issue_id)
    if match is None:
        return issue_id
    message = QUOTED_DATA.sub(r"\g<found>", match["message"])
    return f"{match['type']}: {message}"


def results_url(capsule: dict, /) -> str | None:
    """Where the results of a capsule are, on its branch of its Dandiset repository, gzipped when it holds them so."""
    match = CAPSULE_TAG.search(capsule.get("capsule", ""))
    if match is None:
        return None
    url = f"{RAW}/{ORGANIZATION}/{capsule['dandiset_id']}/{match['capsule_tag']}/derivatives/validation.jsonl"
    # Results over GitHub's 100 MiB limit for a file are only there gzipped, which `results_gzipped` gives as `only`.
    if capsule.get("results_gzipped") in ("true", "only"):
        url = f"{url}{GZIP_SUFFIX}"
    return url


def open_url(url: str, /):
    """Open a public URL, retrying a server error, a rate limit or a dropped connection a few times."""
    request = urllib.request.Request(url, headers={"User-Agent": "dandi-validations-records"})
    for delay in (*RETRY_DELAYS, None):
        try:
            return urllib.request.urlopen(request, timeout=120)
        except urllib.error.HTTPError as error:
            if delay is None or not (error.code >= 500 or error.code == 429):
                raise
        except urllib.error.URLError, TimeoutError, ConnectionError:
            if delay is None:
                raise
        print(f"Retrying {url} in {delay} s.", file=sys.stderr)
        time.sleep(delay)


def read_capsule(capsule: dict, /) -> dict | None:
    """A line of the state: the issues in one capsule's results, or `None` if they cannot be read."""
    url = results_url(capsule)
    if url is None:
        return None
    found: dict[tuple[str, str, str, str], dict] = {}
    try:
        with open_url(url) as response:
            lines = gzip.GzipFile(fileobj=response) if url.endswith(GZIP_SUFFIX) else response
            for line in lines:
                if not line.strip():
                    continue
                record = json.loads(line)
                severity = record.get("severity")
                if severity not in ISSUE_SEVERITIES:
                    continue
                origin = record.get("origin") or {}
                issue_id = record.get("id") or ""
                key = (issue_name(issue_id), severity, origin.get("validator") or "", origin.get("standard") or "")
                entry = found.setdefault(key, {"results": 0, "paths": set(), "ids": collections.Counter()})
                entry["results"] += 1
                entry["ids"][issue_id] += 1
                if record.get("path"):
                    entry["paths"].add(record["path"])
    except (
        urllib.error.URLError,
        TimeoutError,
        ConnectionError,
        EOFError,
        gzip.BadGzipFile,
        json.JSONDecodeError,
    ) as error:
        print(f"::warning::Could not read the results of {capsule['dandiset_id']} at {url}: {error}")
        return None
    issues = [
        {
            "issue": issue,
            "severity": severity,
            "validator": validator,
            "standard": standard,
            "results": entry["results"],
            "files": len(entry["paths"]),
            "ids": dict(sorted(entry["ids"].items())),
        }
        for (issue, severity, validator, standard), entry in sorted(found.items())
    ]
    return {
        "dandiset_id": capsule["dandiset_id"],
        "created_at": capsule["created_at"],
        "counted_by": COUNTED_BY,
        "issues": issues,
    }


# ------------------------------------------------------------------------------------------------
# The state
# ------------------------------------------------------------------------------------------------


def read_state(path: pathlib.Path, /) -> dict[str, dict]:
    """The lines of a state file by Dandiset, or none if there is no such file."""
    if not path.is_file():
        return {}
    lines = (json.loads(line) for line in path.read_text().splitlines() if line.strip())
    return {line["dandiset_id"]: line for line in lines}


def update_state(*, capsules: list[dict], previous: dict[str, dict]) -> tuple[list[dict], dict[str, int]]:
    """The state for these capsules: the previous line of each one that has not changed, and a new line for the rest."""
    kept: list[dict] = []
    to_read: list[dict] = []
    for capsule in capsules:
        line = previous.get(capsule["dandiset_id"])
        if line is not None and line["created_at"] == capsule["created_at"] and line["counted_by"] == COUNTED_BY:
            kept.append(line)
        else:
            to_read.append(capsule)
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as executor:
        read = list(executor.map(read_capsule, to_read))
    state = sorted([*kept, *(line for line in read if line is not None)], key=lambda line: line["dandiset_id"])
    counts = {"kept": len(kept), "read": sum(line is not None for line in read), "unread": read.count(None)}
    return state, counts


def write_state(*, state: list[dict], path: pathlib.Path) -> None:
    path.write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in state))


# ------------------------------------------------------------------------------------------------
# The table of issues
# ------------------------------------------------------------------------------------------------


def issue_rows(state: list[dict], /) -> list[dict]:
    """One row per issue over every line of the state, the issues in the most Dandisets first."""
    groups: dict[tuple[str, str, str, str], dict] = {}
    for line in state:
        for found in line["issues"]:
            key = (found["issue"], found["severity"], found["validator"], found["standard"])
            group = groups.setdefault(
                key, {"by_dandiset": collections.Counter(), "files": 0, "ids": collections.Counter()}
            )
            group["by_dandiset"][line["dandiset_id"]] += found["results"]
            group["files"] += found["files"]
            group["ids"].update(found["ids"])
    rows = []
    for (issue, severity, validator, standard), group in groups.items():
        by_dandiset, ids = group["by_dandiset"], group["ids"]
        examples = sorted(by_dandiset, key=lambda dandiset_id: (-by_dandiset[dandiset_id], dandiset_id))
        rows.append(
            {
                "issue": issue,
                "severity": severity,
                "validator": validator,
                "standard": standard,
                "dandisets": len(by_dandiset),
                "share_of_dandisets": round(len(by_dandiset) / len(state), 4),
                "results": by_dandiset.total(),
                "files": group["files"],
                "ids": len(ids),
                "example_id": min(ids, key=lambda issue_id: (-ids[issue_id], issue_id)),
                "example_dandisets": ",".join(examples[:EXAMPLE_DANDISETS]),
            }
        )
    return sorted(rows, key=lambda row: (-row["dandisets"], -row["results"], row["issue"], row["severity"]))


def cell(value: object, /) -> str:
    """A BIDS-style cell: `n/a` for a missing value, and no tab or line break inside."""
    text = "n/a" if value in ("", None) else str(value)
    return text.replace("\t", " ").replace("\n", " ")


def write_table(*, rows: list[dict], directory: pathlib.Path) -> None:
    lines = ["\t".join(COLUMNS), *("\t".join(cell(row[column]) for column in COLUMNS) for row in rows)]
    (directory / "common_issues.tsv").write_text("\n".join(lines) + "\n")
    sidecar = {column: {"Description": description} for column, description in COLUMNS.items()}
    (directory / "common_issues.json").write_text(json.dumps(sidecar, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--records", type=pathlib.Path, required=True, help="Where `collect` wrote its tables.")
    parser.add_argument(
        "--previous", type=pathlib.Path, help=f"Where the {STATE} of the last run are, one directory per capsule tag."
    )
    arguments = parser.parse_args()

    tables = sorted(arguments.records.rglob("capsules.tsv"))
    if not tables:
        print(f"::error::No capsules.tsv was found under {arguments.records}.", file=sys.stderr)
        return 1
    for table in tables:
        directory = table.parent
        with table.open(newline="") as stream:
            capsules = [row for row in csv.DictReader(stream, delimiter="\t") if row["status"] == "successful"]
        previous_path = (
            arguments.previous / directory.relative_to(arguments.records) / STATE if arguments.previous else None
        )
        previous = read_state(previous_path) if previous_path else {}
        state, counts = update_state(capsules=capsules, previous=previous)
        write_state(state=state, path=directory / STATE)
        write_table(rows=issue_rows(state), directory=directory)
        print(
            f"{directory.name}: {len(capsules)} successful capsules, {counts['kept']} unchanged since the last run, "
            f"{counts['read']} read and {counts['unread']} that could not be read.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
