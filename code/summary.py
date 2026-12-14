"""Draw the state of DANDI Validations as one SVG table, with a TSV of the same numbers.

Standard library only, so the workflow runs it with the Python it already set up. It reads the capsule tables
that `dandi-validations collect` writes: every `capsules.tsv` under `--records`, whether one per capsule tag
(`collect --tags`) or a single table of every capsule. Each row of the summary is one capsule tag, the tag of
the `dandi-validation` image followed by the version of DANDI Validations, as the capsules name it:

- `dandisets`: how many Dandisets have a capsule with that tag.
- `successful`, `pending`, `stalled`, `failed`, `unknown`: how many of those capsules are in each status.
- `without_errors`: how many successful capsules have no result of severity CRITICAL or ERROR.
- `critical`, `error`, `warning`, `hint`, `info`: the results of each severity, over every capsule.
- `assets`, `files_streamed`, `files_missing_content`, `files_with_issues`: the sums of those columns.
  A file with issues has at least one result of severity CRITICAL, ERROR or WARNING.
- `wall_clock_seconds`: the total run time of the capsules; `peak_rss_bytes`: the largest peak memory of one.
- `first_capsule`, `last_capsule`: when the oldest and newest capsules were formed (UTC).

Usage: `python3 code/summary.py --records <directory> --output <directory>`, which writes `summary.svg`,
`summary.tsv` and `summary.tsv.gz`, the same gzipped without a name or a time, which raw.githubusercontent.com serves
as it is. The rows are ordered by their newest capsule, newest first.
"""

import argparse
import csv
import datetime
import gzip
import pathlib
import re
import sys
import typing
import xml.sax.saxutils

#: The capsule tag at the end of a capsule's directory name, `pipeline-{pipeline}_tag-{capsule tag}`.
CAPSULE_TAG = re.compile(r"_tag-(?P<capsule_tag>[A-Za-z0-9_.+-]+)$")
#: The statuses of a capsule, in the order the status bar draws them. Successful and failed never touch, as
#: green and red are hard to tell apart for many readers with a color vision deficiency.
STATUSES = ("successful", "pending", "stalled", "failed", "unknown")
SEVERITIES = ("critical", "error", "warning", "hint", "info")
#: Columns summed over every capsule of a tag; a missing value (`n/a`) counts for nothing.
SUMMED = (*SEVERITIES, "assets", "files_streamed", "files_missing_content", "files_with_issues")
FIELDS = (
    "capsule_tag",
    "dandisets",
    *STATUSES,
    "without_errors",
    *SUMMED,
    "wall_clock_seconds",
    "peak_rss_bytes",
    "first_capsule",
    "last_capsule",
)


# ------------------------------------------------------------------------------------------------
# Reading
# ------------------------------------------------------------------------------------------------


def given(value: str | None, /) -> typing.TypeGuard[str]:
    """Whether a cell holds a value: neither empty nor `n/a`."""
    return value is not None and value.strip() not in ("", "n/a")


def number(value: str | None, /) -> float | None:
    """A cell as a number, or `None` for one that holds no value."""
    return float(value) if given(value) else None


def read_capsules(records: pathlib.Path, /) -> list[dict]:
    """Every capsule of every `capsules.tsv` under a directory."""
    capsules: list[dict] = []
    for table in sorted(records.rglob("capsules.tsv")):
        with table.open(newline="") as stream:
            capsules += csv.DictReader(stream, delimiter="\t")
    return capsules


def capsule_tag(capsule: dict, /) -> str:
    match = CAPSULE_TAG.search(capsule.get("capsule", ""))
    return match.group("capsule_tag") if match else "unknown"


def summarize(*, tag: str, capsules: list[dict]) -> dict:
    """One row of the summary: the capsules of one capsule tag."""
    row: dict = {"capsule_tag": tag, "dandisets": len({capsule["dandiset_id"] for capsule in capsules})}
    for status in STATUSES:
        row[status] = sum(capsule.get("status") == status for capsule in capsules)
    row["without_errors"] = sum(
        capsule.get("status") == "successful"
        and number(capsule.get("critical")) == 0
        and number(capsule.get("error")) == 0
        for capsule in capsules
    )
    for column in SUMMED:
        row[column] = int(sum(number(capsule.get(column)) or 0 for capsule in capsules))
    row["wall_clock_seconds"] = round(sum(number(capsule.get("wall_clock_seconds")) or 0 for capsule in capsules), 1)
    row["peak_rss_bytes"] = int(max((number(capsule.get("peak_rss_bytes")) or 0 for capsule in capsules), default=0))
    created = sorted(capsule["created_at"] for capsule in capsules if given(capsule.get("created_at")))
    row["first_capsule"], row["last_capsule"] = (created[0], created[-1]) if created else (None, None)
    return row


def summarize_all(capsules: list[dict], /) -> list[dict]:
    """A row per capsule tag, ordered by its newest capsule, newest first."""
    by_tag: dict[str, list[dict]] = {}
    for capsule in capsules:
        by_tag.setdefault(capsule_tag(capsule), []).append(capsule)
    rows = [summarize(tag=tag, capsules=tagged) for tag, tagged in by_tag.items()]
    return sorted(rows, key=lambda row: (row["last_capsule"] or "", row["capsule_tag"]), reverse=True)


def write_tsv(*, rows: list[dict], path: pathlib.Path) -> None:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter="\t", lineterminator="\n", restval="n/a")
        writer.writeheader()
        writer.writerows({key: "n/a" if value is None else value for key, value in row.items()} for row in rows)


# ------------------------------------------------------------------------------------------------
# Drawing
# ------------------------------------------------------------------------------------------------

WIDTH = 1420
#: Each row has two lines: the figures and status bar, then the statuses named under the bar.
ROW, LINE = 46, 16
#: The baseline of the column titles, under the title of the group of severities.
TOP = 64
#: Column anchors: the capsule tag from the left, the figures centered on theirs.
NAME_X, DANDISETS_X = 24, 370
STATUS_X, STATUS_WIDTH = 415, 220
#: The bar of Dandisets without errors from its left edge and the percentage right-aligned, under a title
#: centered on both.
CLEAN_X, CLEAN_WIDTH, CLEAN_PERCENT_X = 675, 80, 812
SEVERITY_X = dict(zip(SEVERITIES, (870, 935, 1000, 1065, 1130), strict=True))
FILES_X, LAST_X = 1220, 1340
#: The fixed status colors, which carry no other meaning. A pending or unknown capsule is drawn neutral.
STATUS_CLASS = {"successful": "good", "pending": "neutral", "stalled": "warning", "failed": "critical"}
#: The surface gap between the segments of the status bar.
GAP = 2
#: The statuses named under the status bar wrap before they reach the next column. A character of that 12px
#: text is taken to be at most this wide, in pixels.
STATUS_TEXT_WIDTH, LIST_CHARACTER, SEPARATOR = CLEAN_X - STATUS_X - 24, 6.6, " · "

STYLE = """
  svg { --surface: #fcfcfb; --text-primary: #0b0b0b; --text-secondary: #52514e; --muted: #898781;
        --grid: #e1e0d9; --track: #ecebe6; --series: #2a78d6; }
  @media (prefers-color-scheme: dark) {
    svg { --surface: #1a1a19; --text-primary: #f0efec; --text-secondary: #c3c2b7; --muted: #898781;
          --grid: #2c2c2a; --track: #2c2c2a; --series: #3987e5; }
  }
  text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
         fill: var(--text-primary); font-size: 13px; }
  .surface { fill: var(--surface); }
  .updated { fill: var(--text-secondary); font-size: 12px; }
  .list { fill: var(--text-secondary); font-size: 12px; }
  .head { fill: var(--muted); font-size: 11px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
  .num { font-variant-numeric: tabular-nums; }
  .none { fill: var(--muted); }
  .rule { stroke: var(--grid); stroke-width: 1; }
  .track { fill: var(--track); }
  .bar { fill: var(--series); }
  .good { fill: #0aac23; }
  .warning { fill: #fbb315; }
  .critical { fill: #dc3c3d; }
  .neutral { fill: var(--muted); }
"""


def compact(value: int | None, /) -> str:
    """A count in full below 10,000, and with three significant figures and a suffix above."""
    if value is None:
        return "—"
    if value < 10_000:
        return f"{value:,}"
    scaled = float(value)
    for suffix in ("K", "M", "B"):
        scaled /= 1000
        # Rounding can carry a value up to the next suffix: 999,600 is 1M, not 1000K.
        rounded = float(f"{scaled:.3g}")
        if rounded < 1000 or suffix == "B":
            break
    return f"{rounded:g}{suffix}"


def percent(*, part: int, whole: int) -> str:
    return "—" if not whole else f"{100 * part / whole:.1f}%"


def when(timestamp: str | None, /) -> str:
    if timestamp is None:
        return "—"
    moment = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(datetime.UTC)
    return f"{moment:%Y-%m-%d %H:%M}"


def cell(
    *, x: int, baseline: int, value: str, anchor: str = "start", numeric: bool = False, listed: bool = False
) -> str:
    """One table cell; a missing value or a zero is drawn muted."""
    flags = (("num", numeric), ("list", listed), ("none", value in ("—", "0", "0.0%")))
    classes = " ".join(name for name, on in flags if on)
    attribute = f' class="{classes}"' if classes else ""
    return f'<text x="{x}" y="{baseline}" text-anchor="{anchor}"{attribute}>{xml.sax.saxutils.escape(value)}</text>'


def status_bar(*, index: int, baseline: int, row: dict) -> list[str]:
    """A thin bar of the capsules split by status, with the statuses named under it."""
    middle = baseline - 4
    counts = [(status, row[status]) for status in STATUSES if row[status]]
    total = sum(count for _, count in counts)
    clip = f"status-{index}"
    parts = [
        f'<clipPath id="{clip}"><rect x="{STATUS_X}" y="{middle - 4}" width="{STATUS_WIDTH}" height="8" rx="4"/>'
        "</clipPath>",
        f'<g clip-path="url(#{clip})">',
    ]
    # Each status gets at least a sliver, so that one failed capsule among hundreds still shows.
    widths = [max(STATUS_WIDTH * count / total, 4) for _, count in counts] if total else []
    scale = (STATUS_WIDTH - GAP * (len(widths) - 1)) / sum(widths) if widths else 0
    x = float(STATUS_X)
    for (status, count), width in zip(counts, widths, strict=True):
        drawn = width * scale
        parts.append(
            f'<rect class="{STATUS_CLASS.get(status, "neutral")}" x="{x:.1f}" y="{middle - 4}" '
            f'width="{drawn:.1f}" height="8"><title>{count} {status}</title></rect>'
        )
        x += drawn + GAP
    parts.append("</g>")
    for offset, line in enumerate(status_lines(row), start=1):
        parts.append(cell(x=STATUS_X, baseline=baseline + LINE * offset, value=line, listed=True))
    return parts


def status_lines(row: dict, /) -> list[str]:
    """The statuses named under the status bar, wrapped to the width of the column."""
    lines: list[str] = []
    for named in (f"{row[status]:,} {status}" for status in STATUSES if row[status]):
        if lines and len(lines[-1] + SEPARATOR + named) * LIST_CHARACTER <= STATUS_TEXT_WIDTH:
            lines[-1] += SEPARATOR + named
        else:
            lines.append(named)
    return lines or ["no capsules"]


def row_height(row: dict, /) -> int:
    return ROW + LINE * (len(status_lines(row)) - 1)


def meter(*, baseline: int, part: int, whole: int) -> list[str]:
    """A bar of the share of successful capsules without errors, with its percentage."""
    middle = baseline - 4
    parts = [f'<rect class="track" x="{CLEAN_X}" y="{middle - 4}" width="{CLEAN_WIDTH}" height="8" rx="4"/>']
    if whole and part:
        width = max(CLEAN_WIDTH * part / whole, 8)
        parts.append(f'<rect class="bar" x="{CLEAN_X}" y="{middle - 4}" width="{width:.1f}" height="8" rx="4"/>')
    return [
        *parts,
        cell(x=CLEAN_PERCENT_X, baseline=baseline, value=percent(part=part, whole=whole), anchor="end", numeric=True),
        cell(
            x=CLEAN_PERCENT_X,
            baseline=baseline + LINE,
            value=f"{part:,} of {whole:,}",
            anchor="end",
            numeric=True,
            listed=True,
        ),
    ]


def legend(*, y: int, rows: list[dict]) -> list[str]:
    """The statuses that appear, by color, then what the bar of Dandisets without errors shows.

    Pending and unknown capsules share the neutral color, so they share an entry.
    """
    by_class: dict[str, list[str]] = {}
    for status in STATUSES:
        if any(row[status] for row in rows):
            by_class.setdefault(STATUS_CLASS.get(status, "neutral"), []).append(status)
    parts, x = [], NAME_X
    for kind, statuses in by_class.items():
        label = " or ".join(statuses).capitalize()
        parts += [
            f'<rect class="{kind}" x="{x}" y="{y - 9}" width="10" height="10" rx="2"/>',
            f'<text class="updated" x="{x + 16}" y="{y}">{label}</text>',
        ]
        x += 16 + round(LIST_CHARACTER * len(label)) + 24
    return [
        *parts,
        f'<rect class="bar" x="{x}" y="{y - 9}" width="10" height="10" rx="2"/>',
        f'<text class="updated" x="{x + 16}" y="{y}">'
        "Successful capsules without any result of severity critical or error</text>",
    ]


def draw(*, rows: list[dict], now: datetime.datetime) -> str:
    heights = [row_height(row) for row in rows]
    height = TOP + sum(heights) + 48
    dandisets = sum(row["dandisets"] for row in rows)
    lines = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
            'role="img" aria-labelledby="title desc">'
        ),
        '<title id="title">Summary of the DANDI Validations records</title>',
        (
            f'<desc id="desc">Status and validation results of {dandisets:,} capsules across {len(rows)} capsule '
            f"tags. Updated {now:%Y-%m-%d %H:%M} UTC.</desc>"
        ),
        f"<style>{STYLE}</style>",
        f'<rect class="surface" width="{WIDTH}" height="{height}" rx="8"/>',
        f'<text class="updated" x="{WIDTH - 24}" y="{height - 18}" text-anchor="end">'
        f"Table last updated: {now:%Y-%m-%d %H:%M} UTC</text>",
        *legend(y=height - 18, rows=rows),
    ]
    severities = SEVERITY_X.values()
    lines += [
        f'<text class="head" x="{(min(severities) + max(severities)) // 2}" y="{TOP - 34}" text-anchor="middle">'
        "Results by severity</text>",
        f'<line class="rule" x1="{min(severities) - 28}" x2="{max(severities) + 28}" y1="{TOP - 28}" y2="{TOP - 28}"/>',
        f'<text class="head" x="{NAME_X}" y="{TOP - 12}">Capsule tag</text>',
        f'<text class="head" x="{DANDISETS_X}" y="{TOP - 12}" text-anchor="middle">Dandisets</text>',
        f'<text class="head" x="{STATUS_X}" y="{TOP - 12}">Status</text>',
        f'<text class="head" x="{(CLEAN_X + CLEAN_PERCENT_X) // 2}" y="{TOP - 12}" text-anchor="middle">'
        "Without errors</text>",
        *(
            f'<text class="head" x="{x}" y="{TOP - 12}" text-anchor="middle">{severity}</text>'
            for severity, x in SEVERITY_X.items()
        ),
        f'<text class="head" x="{FILES_X}" y="{TOP - 12}" text-anchor="middle">Files with issues</text>',
        f'<text class="head" x="{LAST_X}" y="{TOP - 12}" text-anchor="middle">Newest (UTC)</text>',
        f'<line class="rule" x1="{NAME_X}" x2="{WIDTH - 24}" y1="{TOP - 6}" y2="{TOP - 6}"/>',
    ]
    top = TOP
    for index, (row, height_of_row) in enumerate(zip(rows, heights, strict=True)):
        baseline = top + 19
        top += height_of_row
        lines.append(cell(x=NAME_X, baseline=baseline, value=row["capsule_tag"]))
        lines.append(
            cell(x=DANDISETS_X, baseline=baseline, value=compact(row["dandisets"]), anchor="middle", numeric=True)
        )
        lines += status_bar(index=index, baseline=baseline, row=row)
        lines += meter(baseline=baseline, part=row["without_errors"], whole=row["successful"])
        for severity, x in SEVERITY_X.items():
            lines.append(cell(x=x, baseline=baseline, value=compact(row[severity]), anchor="middle", numeric=True))
        files_share = percent(part=row["files_with_issues"], whole=row["files_streamed"])
        lines.append(cell(x=FILES_X, baseline=baseline, value=files_share, anchor="middle", numeric=True))
        lines.append(
            cell(
                x=FILES_X,
                baseline=baseline + LINE,
                value=f"{row['files_with_issues']:,} of {row['files_streamed']:,}",
                anchor="middle",
                numeric=True,
                listed=True,
            )
        )
        lines.append(cell(x=LAST_X, baseline=baseline, value=when(row["last_capsule"]), anchor="middle", numeric=True))
        if index < len(rows) - 1:
            lines.append(f'<line class="rule" x1="{NAME_X}" x2="{WIDTH - 24}" y1="{top - 1}" y2="{top - 1}"/>')
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--records", type=pathlib.Path, required=True, help="Where `collect` wrote its tables.")
    parser.add_argument("--output", type=pathlib.Path, required=True, help="Where to write the SVG and the TSVs.")
    arguments = parser.parse_args()

    capsules = read_capsules(arguments.records)
    if not capsules:
        print(f"::error::No capsule was found in a capsules.tsv under {arguments.records}.", file=sys.stderr)
        return 1
    rows = summarize_all(capsules)
    now = datetime.datetime.now(datetime.UTC)
    arguments.output.mkdir(parents=True, exist_ok=True)
    (arguments.output / "summary.svg").write_text(draw(rows=rows, now=now))
    write_tsv(rows=rows, path=arguments.output / "summary.tsv")
    table = (arguments.output / "summary.tsv").read_bytes()
    (arguments.output / "summary.tsv.gz").write_bytes(gzip.compress(table, compresslevel=9, mtime=0))
    print(f"Drew {len(rows)} capsule tags from {len(capsules)} capsules.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
