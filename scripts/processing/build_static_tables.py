"""Step 3 — load the static GTFS .txt tables into tidy Parquet.

Produces analysis-ready files in data/processed/:
  * stops, routes, trips, stop_times, calendar_dates  (typed Parquet)
  * scheduled_stop_times.parquet : stop_times enriched with route + stop + trip
    attributes and a proper timedelta for the (possibly >24h) GTFS clock.

Note: Tisséo ships an *empty* calendar.txt — every service day lives in
calendar_dates.txt, so service-date logic must read that table.

The Tisséo feed is a *rolling* window of ~5 weeks: whichever version happens to be
in `gtfs_static` decides which dates the analysis can even see, and its last days
are a tail with almost no service. `--archive` rebuilds from a specific version kept
by `acquisition/archive_gtfs_static.py`, so "which feed produced these numbers" is a
recorded argument instead of a manual unzip nobody remembers doing.

Run:
    python scripts/processing/build_static_tables.py
    python scripts/processing/build_static_tables.py --archive \\
        data/Toulouse/raw/gtfs_archive/Tisseo_GTFS_20260728_20260831_a060e561.zip
"""
import argparse
import zipfile
from pathlib import Path

import pandas as pd

from loadmodel import sources as config

ROUTE_TYPE = {0: "tram", 1: "metro", 2: "rail", 3: "bus",
              4: "ferry", 5: "cable_tram", 6: "aerial_lift", 7: "funicular"}


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(config.GTFS_STATIC_DIR / f"{name}.txt", dtype=str)


def gtfs_time_to_timedelta(s: pd.Series) -> pd.Series:
    """GTFS times can exceed 24:00:00 (trips after midnight)."""
    parts = s.str.split(":", expand=True).astype("Int64")
    return pd.to_timedelta(
        parts[0] * 3600 + parts[1] * 60 + parts[2], unit="s")


def restore_archive(zip_path: Path) -> None:
    """Put an archived feed version back into the working `gtfs_static` directory."""
    dst = config.GTFS_STATIC_DIR
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dst)
        names = z.namelist()
    print(f"restored {zip_path.name} -> {dst} ({len(names)} tables)")


def build() -> None:
    config.TOULOUSE.ensure()
    routes = _read("routes")
    routes["route_type"] = routes["route_type"].astype(int)
    routes["mode"] = routes["route_type"].map(ROUTE_TYPE).fillna("other")

    stops = _read("stops")
    stops[["stop_lat", "stop_lon"]] = stops[["stop_lat", "stop_lon"]].astype(float)

    trips = _read("trips")
    stop_times = _read("stop_times")
    stop_times["stop_sequence"] = stop_times["stop_sequence"].astype(int)
    stop_times["arrival_td"] = gtfs_time_to_timedelta(stop_times["arrival_time"])
    stop_times["departure_td"] = gtfs_time_to_timedelta(stop_times["departure_time"])

    calendar_dates = _read("calendar_dates")

    # Persist typed base tables
    for name, df in {"routes": routes, "stops": stops, "trips": trips,
                     "stop_times": stop_times, "calendar_dates": calendar_dates}.items():
        df.to_parquet(config.PROCESSED / f"{name}.parquet", index=False)

    # Analysis-ready join: every scheduled stop with its route/mode + stop coords
    scheduled = (stop_times
                 .merge(trips[["trip_id", "route_id", "service_id",
                               "direction_id", "trip_headsign"]], on="trip_id")
                 .merge(routes[["route_id", "route_short_name", "mode"]], on="route_id")
                 .merge(stops[["stop_id", "stop_name", "stop_lat", "stop_lon"]], on="stop_id"))
    scheduled.to_parquet(config.PROCESSED / "scheduled_stop_times.parquet", index=False)

    print("Wrote processed tables to", config.PROCESSED)
    print(f"  scheduled_stop_times: {len(scheduled):,} rows")
    print("  service days covered:",
          calendar_dates["date"].min(), "->", calendar_dates["date"].max())
    print("  trips per mode:")
    print(trips.merge(routes[["route_id", "mode"]], on="route_id")["mode"]
          .value_counts().to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build Toulouse's tidy Parquet tables.")
    ap.add_argument("--archive", type=Path, default=None,
                    help="archived GTFS zip to restore into gtfs_static before building")
    args = ap.parse_args()
    config.TOULOUSE.ensure()
    if args.archive is not None:
        restore_archive(args.archive)
    build()
