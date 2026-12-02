"""Daily cut — consolidate per-minute GTFS-RT snapshots into one file per day.

The collector writes ~1,400 tiny snapshot parquets per day per city into
`<city>/raw/gtfs_rt/`. This groups them by **local calendar day** (the city's own
timezone, not the server's) and merges every *completed* day into a single
`<city>/gtfs_rt_daily/<kind>_YYYYMMDD.parquet`, deleting the sources. Each daily
file is thus one clean local day.

**Identical rows are collapsed, keeping the earliest `feed_timestamp`.** Toulouse
re-publishes the same prediction for the same (trip, stop) every minute until it
changes: measured over a real day, 84% of rows are exact repeats, and dropping
them takes the year from ~82 GB to ~13 GB. Keeping the *first* occurrence is what
makes this lossless for analysis — you still know the instant each distinct
prediction appeared, so prediction evolution stays reconstructible. What is lost
is only how many times an unchanged value was re-broadcast, which no
service-quality metric uses. Pass `--raw` to keep every tick verbatim.

The file prefix follows what the city's feed actually carries — `trip_updates_`
for Toulouse, `vehicle_positions_` for Brno — so a daily file is never mistaken
for the other schema.

Filenames carry the UTC capture time; we convert it to the city's local zone to
decide which local day each snapshot belongs to. The current local day is left
untouched (still being collected). This matters on a shared server: the process
timezone says nothing about where the data came from.

Usage:
    python consolidate_daily.py                     # Toulouse, completed days
    python consolidate_daily.py --city Brno
    python consolidate_daily.py --dry-run           # show what would happen
    python consolidate_daily.py --raw               # keep every tick, no collapsing
    python consolidate_daily.py --all               # also today (only if collector stopped)
"""
import argparse
import re
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from loadmodel import sources

_TS = r"(\d{8}T\d{6}Z)"


def _local_day(fname: str, prefix: str, tz: ZoneInfo) -> str | None:
    """City-local calendar date (YYYYMMDD) of a snapshot's UTC filename."""
    m = re.search(rf"{re.escape(prefix)}{_TS}\.parquet$", fname)
    if not m:
        return None
    dt_utc = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return dt_utc.astimezone(tz).strftime("%Y%m%d")


def collapse_repeats(df: pd.DataFrame) -> pd.DataFrame:
    """Drop rows identical in everything but when they were observed.

    Sorted by `feed_timestamp` first so `keep="first"` really means the earliest
    observation and not merely whichever file happened to be read first.
    """
    cols = [c for c in df.columns if c != "feed_timestamp"]
    return (df.sort_values("feed_timestamp", kind="stable")
              .drop_duplicates(subset=cols, keep="first")
              .reset_index(drop=True))


def consolidate(city_name: str = "Toulouse", dry_run: bool = False,
                include_today: bool = False, raw: bool = False) -> None:
    city = sources.city(city_name)
    city.ensure()
    tz = ZoneInfo(city.tz)
    prefix = city.rt_prefix

    files = sorted(city.gtfs_rt_dir.glob(f"{prefix}*.parquet"))
    by_day: dict[str, list] = defaultdict(list)
    for f in files:
        day = _local_day(f.name, prefix, tz)
        if day:
            by_day[day].append(f)

    today = datetime.now(tz).strftime("%Y%m%d")      # current *local* day
    days = sorted(d for d in by_day if include_today or d < today)
    if not days:
        print(f"[{city.name}] Nothing to consolidate "
              f"(only today's snapshots present, or none at all).")
        return

    for day in days:
        day_files = by_day[day]
        out = city.rt_daily_dir / f"{prefix}{day}.parquet"
        df = pd.concat((pd.read_parquet(f) for f in day_files), ignore_index=True)
        if out.exists():                                 # fold into an existing daily file
            df = pd.concat([pd.read_parquet(out), df], ignore_index=True).drop_duplicates()

        n_read = len(df)
        if not raw:
            df = collapse_repeats(df)
        kept = "" if raw else f", {len(df) / n_read * 100:.0f}% kept after collapsing"

        if dry_run:
            print(f"[dry-run] [{city.name}] {day}: {len(day_files):>4} files -> {out.name} "
                  f"({n_read:,} rows{kept}), sources kept")
            continue

        df.to_parquet(out, index=False)
        n_written = pd.read_parquet(out, columns=["trip_id"]).shape[0]
        assert n_written == len(df), "row-count mismatch; keeping sources"
        for f in day_files:
            f.unlink()
        size_mb = out.stat().st_size / 1e6
        print(f"[{city.name}] {day}: {len(day_files):>4} files -> {out.name} "
              f"({n_written:,} rows{kept}, {size_mb:.1f} MB); sources removed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Consolidate a day of GTFS-RT snapshots.")
    ap.add_argument("--city", default="Toulouse", choices=tuple(sources.CITIES))
    ap.add_argument("--dry-run", action="store_true", help="preview, delete nothing")
    ap.add_argument("--raw", action="store_true",
                    help="keep every tick verbatim instead of collapsing repeats")
    ap.add_argument("--all", action="store_true", dest="include_today",
                    help="also consolidate today (use only if the collector is stopped)")
    args = ap.parse_args()
    consolidate(args.city, args.dry_run, args.include_today, args.raw)
