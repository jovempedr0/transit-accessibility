"""Archive each distinct version of the static GTFS — Toulouse (Tisséo) and Brno (KORDIS).

Tisséo republishes the feed **every day at 4:15**, and each version only covers
~5 weeks ahead (rolling window). Each version is therefore ephemeral: if nobody
downloads it on the right day, that timetable is gone. transport.data.gouv.fr
archives versions, but keeps only recent ones — an old feed cannot be recovered.

This matters now for a concrete reason: the current feed is **summer service**,
~12% lighter than the annual average, while the demand anchors come from the
EMC² 2023, collected during term time. Pairing the two inflates saturation. The
*rentrée* feed appears once the window reaches September — around 05/08/2026.
This script makes sure the transition is captured.

Brno is far less urgent — IDS JMK republishes **weekly** (Sunday 12:00) and each
version is valid for ~5 months — but the same deduplicated archiving applies:
without it there is no way to reconstruct which timetable was in force on a past
date.

Unlike `download_static.py`, it **does not touch the working feed**: it only
archives. The processed tables the model relies on must not change on their own.

Usage:
    python scripts/acquisition/archive_gtfs_static.py
    python scripts/acquisition/archive_gtfs_static.py --city Brno
    python scripts/acquisition/archive_gtfs_static.py --dry-run

Ideally daily. To schedule it, see scripts/services/.
"""
import argparse
import csv
import hashlib
import io
import zipfile
from datetime import date, datetime, timezone

import requests

from loadmodel import sources

# Start of the French school year: from here on the feed is no longer summer service.
# Only meaningful for Toulouse, where the summer-supply / term-time-demand mismatch exists.
RENTREE = date(2026, 9, 1)

# Term-time weekdays needed for a reliable weekday average. A full week: with
# fewer, the average is hostage to one atypical day.
MIN_TERM_WEEKDAYS = 5


def feed_validity(payload: bytes):
    """First and last service date, and number of term-time weekdays.

    The two cities encode the calendar in opposite ways, and reading only one of
    them gives the wrong answer for the other:

    - Tisséo leaves `calendar.txt` **empty** and enumerates every service day in
      `calendar_dates.txt` (exception_type=1).
    - IDS JMK uses `calendar.txt` (weekly mask + start/end) and reserves
      `calendar_dates.txt` almost entirely for *exclusions* (exception_type=2) —
      reading only the inclusions there would report a validity of a few stray
      days instead of the real ~5 months.

    So the validity is the union of the two: the enumerated dates and the
    declared intervals.

    `term_weekdays` is only counted when the feed enumerates days explicitly
    (Toulouse); with a weekly mask the count would require expanding the
    calendar, and the rentrée criterion does not apply to Brno anyway. In that
    case, None.

    Counting term-time weekdays, rather than just testing whether the feed
    "reaches September", is what matters: a feed covering only 1 and 2 September
    crosses the rentrée but does not sustain a weekday average. We need a full
    week.
    """
    fmt = lambda s: date(int(s[:4]), int(s[4:6]), int(s[6:8]))

    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        names = set(z.namelist())

        enumerated = set()
        if "calendar_dates.txt" in names:
            with z.open("calendar_dates.txt") as f:
                for r in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig")):
                    if r.get("date") and r.get("exception_type") == "1":
                        enumerated.add(fmt(r["date"]))

        spans = []
        if "calendar.txt" in names:
            with z.open("calendar.txt") as f:
                for r in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig")):
                    if r.get("start_date") and r.get("end_date"):
                        spans.append((fmt(r["start_date"]), fmt(r["end_date"])))

    bounds = sorted(enumerated) + [d for s in spans for d in s]
    if not bounds:
        return None, None, None

    term_wd = None
    if enumerated and not spans:
        term_wd = sum(1 for d in enumerated if d >= RENTREE and d.weekday() < 5)
    return min(bounds), max(bounds), term_wd


def already_archived(manifest, digest):
    """Do we already have this version? Compares by content hash.

    The feed is republished even when nothing changed; without deduplication the
    archive would grow ~8.6 MB (Toulouse) or ~10.6 MB (Brno) per run with no gain
    in information.
    """
    if not manifest.exists():
        return None
    with manifest.open() as f:
        for row in csv.DictReader(f):
            if row["sha256"] == digest:
                return row["file"]
    return None


def append_manifest(manifest, row):
    """Append a row, rewriting the file if the schema has changed.

    Without this check, a column change would write new rows under the old
    header — the values would be misaligned and the manifest silently corrupted
    over weeks of collection.
    """
    fields = list(row)
    old = []
    if manifest.exists():
        with manifest.open(newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames == fields:
                with manifest.open("a", newline="") as g:
                    csv.DictWriter(g, fieldnames=fields).writerow(row)
                return
            old = list(reader)

    with manifest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        for r in old:
            w.writerow({k: r.get(k, "") for k in fields})
        w.writerow(row)


def main(city_name="Toulouse", dry_run=False):
    city = sources.city(city_name)
    city.archive_dir.mkdir(parents=True, exist_ok=True)
    manifest = city.archive_dir / "manifest.csv"

    print(f"Downloading static GTFS — {city.name} ({city.gtfs_static_refresh}) ...")
    r = requests.get(city.gtfs_static_url, timeout=180)
    r.raise_for_status()
    payload = r.content
    digest = hashlib.sha256(payload).hexdigest()

    start, end, term_wd = feed_validity(payload)
    if start is None:
        raise SystemExit("feed has no calendar dates — aborted")

    print(f"  validity : {start} -> {end}  ({(end - start).days + 1} days)")
    print(f"  size     : {len(payload) / 1e6:.1f} MB")
    print(f"  sha256   : {digest[:16]}...")
    if term_wd is not None:
        print(f"  term-time weekdays (>= {RENTREE}): {term_wd}")

    seen = already_archived(manifest, digest)
    if seen:
        print(f"  already archived as {seen} — nothing to do")
        return

    name = f"{city.operator}_GTFS_{start:%Y%m%d}_{end:%Y%m%d}_{digest[:8]}.zip"
    dest = city.archive_dir / name

    if dry_run:
        print(f"  [dry-run] would write {dest}")
    else:
        dest.write_bytes(payload)
        append_manifest(manifest, {
            "file": name,
            "fetched_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "valid_from": start.isoformat(),
            "valid_to": end.isoformat(),
            "bytes": len(payload),
            "sha256": digest,
            "term_weekdays": "" if term_wd is None else term_wd,
        })
        print(f"  -> archived: {dest.name}")

    if term_wd is None:
        return

    if term_wd >= MIN_TERM_WEEKDAYS:
        print()
        print("  *** USABLE TERM-TIME FEED ***")
        print(f"  {term_wd} term-time weekdays — enough for a reliable average.")
        print("  Resolves the summer-supply / term-time-demand mismatch:")
        print("  reprocess with scripts/processing/build_static_tables.py and")
        print("  redo the calculations in docs/toulouse_network_assessment.md, section 2.")
    elif term_wd:
        print(f"  crosses the rentrée, but with only {term_wd} term-time weekday(s) "
              f"— not enough (we want >= {MIN_TERM_WEEKDAYS}). Keep archiving.")
    else:
        print(f"  still entirely summer — {(RENTREE - end).days} more day(s) "
              f"of validity needed to reach the rentrée")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--city", default="Toulouse", choices=tuple(sources.CITIES),
                    help="which feed to archive (default: Toulouse)")
    ap.add_argument("--dry-run", action="store_true",
                    help="download and report, but write nothing")
    args = ap.parse_args()
    main(args.city, args.dry_run)
