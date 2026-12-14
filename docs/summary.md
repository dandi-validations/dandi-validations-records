# Summary

[`code/summary.py`](../code/summary.py) summarizes the records that the **Collect records** workflow has just collected, one row per capsule tag.
A capsule tag is the tag of the `dandi-validation` image followed by the version of DANDI Validations that formed the capsule.
The rows are ordered by their newest capsule, newest first.

## Branches

- `main` holds the script and the workflow that runs it after each collection.
- `summary` holds `summary.svg`, which the README embeds, `summary.tsv`, and `summary.tsv.gz`, the same gzipped.
  Every run replaces it with a single commit, so it has no history of its own.

## Columns

- **Dandisets** (`dandisets`): how many Dandisets have a capsule with that tag.
- **Status** (`successful`, `pending`, `stalled`, `failed`, `unknown`): how many of those capsules are in each status, drawn in that order.
  Pending and unknown capsules share the neutral color.
- **Without errors** (`without_errors`): how many successful capsules have no result of severity CRITICAL or ERROR, out of the successful capsules.
- **Results by severity** (`critical`, `error`, `warning`, `hint`, `info`): the results of each severity, over every capsule.
  Counts of 10,000 or more are shortened, e.g. 12.9K; the TSV gives them in full.
- **Files with issues** (`files_with_issues` of `files_streamed`): the files with at least one result of severity CRITICAL, ERROR or WARNING, out of the files whose content was streamed.
- **Newest** (`last_capsule`): when the newest capsule was formed (UTC).

The TSV also gives the sums of `assets` and `files_missing_content`, the total run time (`wall_clock_seconds`), the largest peak memory of one run (`peak_rss_bytes`) and when the oldest capsule was formed (`first_capsule`).
A sum counts a capsule that records no value (`n/a`), such as one that failed, as 0.
