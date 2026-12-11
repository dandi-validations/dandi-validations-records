# DANDI Validations (Records)

The records of [DANDI Validations](https://github.com/dandi-validations/dandi-validations), a table of every validation capsule of every Dandiset repository of the [dandi-validations](https://github.com/dandi-validations) organization.

The records of each capsule tag are on the branch named exactly by it, the image's validator version code followed by the version of DANDI Validations (e.g. `d0.82.0s0.14.0n0.7.2p4.2.0h6.2.0b3.0.2v0.12.0`):

- `capsules.tsv` has one row per Dandiset validated with that tag.
  Each row gives the capsule's status (pending, stalled, failed or successful), its inputs, the image's digest, the run's resource usage, and its counts of results by severity.
- `capsules.json` describes those columns, BIDS-style.

`main` holds only the **Collect records** workflow, which updates the branches every 6 hours, and on demand.
It runs `dandi-validations collect --tags` from the `main` branch of [dandi-validations/dandi-validations](https://github.com/dandi-validations/dandi-validations).
The records are kept here, apart from that code, so that their commits stay out of its history.
