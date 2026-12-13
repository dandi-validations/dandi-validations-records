# Agent instructions

These follow [CodyCBakerPhD/historia](https://github.com/CodyCBakerPhD/historia/blob/main/AGENTS.md), as those of [dandi-validations](https://github.com/dandi-validations/dandi-validations/blob/main/AGENTS.md) do.
This repository is not a package.
`main` holds the Collect records and Watch jobs workflows and the scripts in `code/` that they run, and the records are on the branches they write.

## Commits and PRs

- Always run `pre-commit` before committing and pushing changes
- Always link PRs to issues when possible
- PR titles should be human-readable and in the past tense. They should NOT use conventional commit style.
- Every commit must include a `Co-Authored-By` trailer identifying your tool name and version and your underlying model and version. Format (replace all `<…>` placeholders with actual values): `Co-Authored-By: <Tool> <tool-version> / <Model> <model-version> <noreply@vendor-domain>`

## Versioning and changelog

- Nothing here is released, so there is no version to bump and no `CHANGELOG.md`. The workflows run whatever `main` holds on their next run. Describe a change in its PR.

## Records

- What the workflows write is described in several places, which must agree: the header comments of the workflows, `README.md`, the module docstrings in `code/`, the files in `docs/`, and the column descriptions that the scripts write beside each table. A change to what is written updates all of them in the same PR.
- Change `COUNTED_BY` in `code/common_issues.py` whenever the rules that count issues change, so that every capsule is read again.
- The scripts in `code/` use the standard library only, since the workflows run them with the Python they set up and install nothing for them. That Python is the version in `pyproject.toml` and `default_language_version` in `.pre-commit-config.yaml`, which change together.

## Code style

- Require keyword-only arguments `(*, ...)` for multi-input functions. For any function with exactly one caller-supplied parameter (excluding `self` and `cls`), require positional-only usage with the `/` designator.
- Always add new imports at the top of the file.
- Use the full module import style (e.g., `import xyz; xyz.abc`) rather than `from xyz import abc`.
- Prefer assigning return values to named locals before `return` when this improves readability and debugger breakpoint placement.
- Avoid excessive em-dashes, colons, and semicolons in written text such as documentation. Prefer breaking into separate, shorter sentences instead.
- Keep inline comments sparse. Only explain non-obvious "why", not "what" the code does. Prefer self-documenting code and clear names over narration; do not annotate routine logic.

## Checking a change

- There are no tests. Check a change to `code/` by running it on the records of a branch, before and after the change, and comparing what it writes. Copy each branch's `capsules.tsv` into its own directory under `--records`, and pass the branches as `--previous` so that `code/common_issues.py` reads only the capsules that changed.
  `code/jobs.py` asks GitHub for the state of the moment, so check it instead against a stand-in for `GitHub._send` that answers the same requests the same way.
