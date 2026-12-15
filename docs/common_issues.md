# Common issues

[`code/common_issues.py`](../code/common_issues.py) counts the issues in the results of every successful capsule, per capsule tag.
The **Collect records** workflow runs it after each collection, and commits what it writes to the tag's branch beside `capsules.tsv`.

## Two layers

- `capsule_issues.jsonl` is the state, with one line per successful capsule.
  Each line names the Dandiset, the `created_at` of the run whose results were read, and the issues found in them.
  Each issue keeps the number of results of every full ID, so the table can be grouped by other rules without reading the results again.
- `common_issues.tsv` is the table, with one row per issue over every line of the state, described by `common_issues.json`.
  A dashboard can read either: the table for the most common issues, or the state for the issues of one Dandiset.

A capsule's results are its `derivatives/validation.jsonl`, read from its branch of its Dandiset repository.
They are read gzipped, from `derivatives/validation.jsonl.gz`, when `capsules.tsv` says the capsule holds that copy (`results_gzipped` is `true` or `only`).
A capsule whose results exceed GitHub's 100 MiB limit for a file holds them gzipped only.
Each run reads only the results of capsules whose `created_at` differs from the state on the tag's branch, and keeps every other line as it was.
A capsule whose results cannot be read is left out of the state, with a warning, until a run can read them.
When the rules below change, so does the `counted_by` of each new line, and every capsule is read again.

## What an issue is

An issue is the `id` of a result, grouped so that one issue is counted once wherever it is.

- pynwb names the object of each issue in its ID, as in `pynwb.VectorIndex/description (units/spike_times_index): argument missing`.
  The object is dropped, which leaves `pynwb.VectorIndex/description: argument missing`.
- Some pynwb messages also quote the data that the file holds there, after `got non-array data`.
  That is dropped too.
- Every other ID is its own issue.

Results of severity INFO record what a validation did, such as streaming a file, rather than a problem, so they are not issues.

## Columns of `common_issues.tsv`

- **issue**, **severity**, **validator**, **standard**: the issue, and where its results come from.
- **dandisets**: how many Dandisets have at least one result of it.
- **share_of_dandisets**: that count over the number of lines in the state.
- **results** and **files**: how many results of it, and how many files they are in.
- **ids**: how many distinct IDs were grouped into it.
- **example_id**: the ID with the most results.
- **example_dandisets**: up to five Dandisets, those with the most results first.
