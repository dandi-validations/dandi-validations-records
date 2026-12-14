"""Gzip the records of each capsule tag that the dashboard reads, and list them with their SHA-256 in a manifest.

Standard library only, so the workflow runs it with the Python it already set up. For every `capsules.tsv` under
`--records`, one per capsule tag, it writes beside it:

- a gzipped copy of each of `capsules.tsv`, `common_issues.tsv` and `capsule_issues.jsonl`, named with `.gz` added.
- `manifest.json`, which lists each of those files by name, with the SHA-256 and size in bytes of its content and the
  name and size of its gzipped copy.

raw.githubusercontent.com serves a gzipped file as it is, where it compresses a text file again each time one of its
caches fetches it. A reader that keeps what it downloaded reads the manifest first, then downloads only the files whose
SHA-256 differs from the one it kept.
Each copy records neither a name nor a time, so the same table always gives the same copy, and a tag's branch changes
only when its records do.

Usage: `python3 code/manifest.py --records <directory>`.
"""

import argparse
import gzip
import hashlib
import json
import pathlib
import sys

MANIFEST = "manifest.json"
#: The files of each capsule tag's branch that the dashboard reads.
LISTED = ("capsules.tsv", "common_issues.tsv", "capsule_issues.jsonl")


def gzipped(content: bytes, /) -> bytes:
    """A gzipped copy of the content, which records neither a name nor a time."""
    copy = gzip.compress(content, compresslevel=9, mtime=0)
    return copy


def write_gzipped(*, directory: pathlib.Path) -> dict[str, dict]:
    """Write the gzipped copy of each listed file in a directory, and describe them for its manifest."""
    files = {}
    for name in LISTED:
        path = directory / name
        if not path.is_file():
            continue
        content = path.read_bytes()
        copy = gzipped(content)
        (directory / f"{name}.gz").write_bytes(copy)
        files[name] = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content),
            "gzip": f"{name}.gz",
            "gzip_bytes": len(copy),
        }
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--records", type=pathlib.Path, required=True, help="Where `collect` and `common_issues.py` wrote the records."
    )
    arguments = parser.parse_args()

    tables = sorted(arguments.records.rglob("capsules.tsv"))
    if not tables:
        print(f"::error::No capsules.tsv was found under {arguments.records}.", file=sys.stderr)
        return 1
    for table in tables:
        directory = table.parent
        files = write_gzipped(directory=directory)
        (directory / MANIFEST).write_text(json.dumps({"files": files}, indent=2) + "\n")
        before = sum(entry["bytes"] for entry in files.values())
        after = sum(entry["gzip_bytes"] for entry in files.values())
        print(f"{directory.name}: gzipped {len(files)} files, {before} bytes to {after}.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
