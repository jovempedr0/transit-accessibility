"""Daily cut — consolidate per-minute VéloToulouse snapshots into one file per day.

Companion to consolidate_daily.py (which does this for GTFS-RT). The collector
writes ~1,400 tiny `status_<UTC>.parquet` files per day into
`data/raw/velotoulouse/`. This groups them by **local calendar day (00:00-23:59
Europe/Paris)** and merges every *completed* local day into a single
`status_daily_YYYYMMDD.parquet` in the same folder, deleting the sources.

The daily files stay in `data/raw/velotoulouse/` so `load_velo` picks them up
transparently (its `status_*.parquet` glob matches both the per-minute and the
daily files; consolidation removes the per-minute sources so nothing is
double-counted). The current local day is left untouched (still being collected).

Usage:
    python consolidate_velo.py            # consolidate completed days, delete sources
    python consolidate_velo.py --dry-run  # show what would happen, delete nothing
    python consolidate_velo.py --all      # also consolidate today (use only if collector stopped)
"""
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from loadmodel import sources as config

PARIS = ZoneInfo("Europe/Paris")
# matches only the per-minute snapshots, never the daily output (status_daily_*)
_PAT = re.compile(r"status_(\d{8}T\d{6}Z)\.parquet$")


def _local_day(fname: str) -> str | None:
    """Europe/Paris calendar date (YYYYMMDD) of a snapshot's UTC filename."""
    m = _PAT.search(fname)
    if not m:
        return None
    dt_utc = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return dt_utc.astimezone(PARIS).strftime("%Y%m%d")


def consolidate(dry_run: bool = False, include_today: bool = False) -> None:
    config.TOULOUSE.ensure()
    files = [f for f in sorted(config.VELO_DIR.glob("status_*.parquet"))
             if _PAT.search(f.name)]
    by_day: dict[str, list] = defaultdict(list)
    for f in files:
        day = _local_day(f.name)
        if day:
            by_day[day].append(f)

    today = datetime.now(PARIS).strftime("%Y%m%d")   # current *local* day
    days = sorted(d for d in by_day if include_today or d < today)
    if not days:
        print("Nothing to consolidate (only today's snapshots present).")
        return

    for day in days:
        day_files = by_day[day]
        out = config.VELO_DIR / f"status_daily_{day}.parquet"
        df = pd.concat((pd.read_parquet(f) for f in day_files), ignore_index=True)
        if out.exists():                                 # fold into an existing daily file
            df = pd.concat([pd.read_parquet(out), df], ignore_index=True).drop_duplicates()

        if dry_run:
            print(f"[dry-run] {day}: {len(day_files):>4} files -> {out.name} "
                  f"({len(df):,} rows), sources kept")
            continue

        df.to_parquet(out, index=False)
        n_written = pd.read_parquet(out, columns=["station_id"]).shape[0]
        assert n_written == len(df), "row-count mismatch; keeping sources"
        for f in day_files:
            f.unlink()
        size_mb = out.stat().st_size / 1e6
        print(f"{day}: {len(day_files):>4} files -> {out.name} "
              f"({n_written:,} rows, {size_mb:.1f} MB); sources removed")


if __name__ == "__main__":
    consolidate(dry_run="--dry-run" in sys.argv, include_today="--all" in sys.argv)
