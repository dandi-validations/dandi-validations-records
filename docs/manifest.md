# Manifest

[`code/manifest.py`](../code/manifest.py) gzips the files of each capsule tag's branch that the [dashboard](https://github.com/dandi-validations/dandi-validations-dashboard) reads, and lists them in `manifest.json`.
The **Collect records** workflow runs it after counting the issues, and commits what it writes to the tag's branch beside the tables.

## Gzipped copies

`capsules.tsv`, `common_issues.tsv` and `capsule_issues.jsonl` each have a gzipped copy beside them, named with `.gz` added, e.g. `capsules.tsv.gz`.
raw.githubusercontent.com serves a gzipped file as it is.
It compresses a text file again each time one of its caches fetches it, which a copy compressed once spares it.
A copy records neither a name nor a time, so the same table always gives the same copy, and a branch changes only when its records do.

The summary branch holds `summary.tsv.gz` beside `summary.tsv` in the same way, written by [`code/summary.py`](../code/summary.py).

## `manifest.json`

It lists each of the three files by name, under `files`:

- **sha256**: the SHA-256 of the file's content, which is also what its gzipped copy unpacks to.
- **bytes**: the size of the file, in bytes.
- **gzip**: the name of its gzipped copy.
- **gzip_bytes**: the size of that copy, in bytes.

```json
{
  "files": {
    "capsules.tsv": {
      "sha256": "34f8e9ab7fa6e7f768581e645e0b6a80db773b4be971b581dd436ced5abb0ebe",
      "bytes": 332617,
      "gzip": "capsules.tsv.gz",
      "gzip_bytes": 56445
    }
  }
}
```

A reader that keeps what it downloaded reads the manifest first, then downloads only the files whose SHA-256 differs from the one it kept.
The results of each capsule are not on these branches, so `capsules.tsv` gives theirs instead: `results_sha256` is the SHA-256 of a capsule's `derivatives/validation.jsonl`, and `results_gzipped` says whether the capsule also holds it gzipped, as `derivatives/validation.jsonl.gz`.
Capsules formed by versions of DANDI Validations before 0.14.0 hold no gzipped copy.
From version 0.17.0, a capsule whose results exceed GitHub's 100 MiB limit for a file holds them gzipped only, which `results_gzipped` gives as `only`, and `results_sha256` is then the SHA-256 of what the gzipped copy unpacks to.
