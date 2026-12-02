"""Step 2b — recurring VéloToulouse GBFS collector.

Companion to collect_gtfs_rt.py, but for the bike-sharing feed. Each run fetches
the GBFS ``station_status`` feed and appends one compact Parquet snapshot with a
single tidy row per station. Run it on a schedule (e.g. every 60 s, matching the
feed's refresh) to accumulate the time series needed for the temporal analyses
(occupancy profiles, stockout probability, persistent breakdowns, rebalancing).

Design choices vs the original JSON snapshotting in download_static.py:
  - Parquet (one row/station) instead of full JSON  -> ~50x smaller, fast to glob.
  - station_information (name/lat/lon/capacity, slow-changing) saved once per day.
  - de-duplication on the feed's ``last_updated`` so identical snapshots are skipped.

Flattened schema (one row per station):
    snapshot                       : UTC datetime of the feed (last_updated)
    station_id
    num_bikes_available, num_docks_available
    num_bikes_disabled, num_docks_disabled
    num_bikes_electrical_available, num_bikes_mechanical_available
    is_installed, is_renting, is_returning
    last_reported                  : POSIX seconds reported by the station
"""
from datetime import datetime, timezone

import pandas as pd
import requests

from loadmodel import sources as config

_MARKER = config.VELO_DIR / "_last_status.txt"


def _get(url: str) -> requests.Response:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r


def discover_feeds() -> dict:
    """Resolve the GBFS discovery document to a {feed_name: url} mapping."""
    root = _get(config.VELOTOULOUSE_GBFS).json()
    return {f["name"]: f["url"]
            for lang in root["data"].values() for f in lang["feeds"]}


def _vehicle_counts(station: dict) -> tuple[int, int]:
    """Return (mechanical, electrical) available from vehicle_types_available."""
    mech = elec = 0
    for it in station.get("vehicle_types_available", []) or []:
        vt = it.get("vehicle_type_id")
        if vt == "mechanical":
            mech = it.get("count", 0)
        elif vt == "electrical":
            elec = it.get("count", 0)
    return mech, elec


def flatten_status(payload: dict) -> pd.DataFrame:
    feed_ts = datetime.fromtimestamp(payload["last_updated"], tz=timezone.utc)
    rows = []
    for s in payload.get("data", {}).get("stations", []):
        mech, elec = _vehicle_counts(s)
        rows.append({
            "snapshot": feed_ts,
            "station_id": s.get("station_id"),
            "num_bikes_available": s.get("num_bikes_available"),
            "num_docks_available": s.get("num_docks_available"),
            "num_bikes_disabled": s.get("num_bikes_disabled"),
            "num_docks_disabled": s.get("num_docks_disabled"),
            "num_bikes_mechanical_available": mech,
            "num_bikes_electrical_available": elec,
            "is_installed": s.get("is_installed"),
            "is_renting": s.get("is_renting"),
            "is_returning": s.get("is_returning"),
            "last_reported": s.get("last_reported"),
        })
    return pd.DataFrame(rows)


def snapshot_station_information(feeds: dict) -> None:
    """Save station_information at most once per calendar day (UTC)."""
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    out = config.VELO_DIR / f"station_information_{day}.json"
    if out.exists() or "station_information" not in feeds:
        return
    out.write_bytes(_get(feeds["station_information"]).content)
    print(f"  -> station_information refreshed ({out.name})")


def collect_once() -> pd.DataFrame:
    config.TOULOUSE.ensure()
    feeds = discover_feeds()
    snapshot_station_information(feeds)

    payload = _get(feeds["station_status"]).json()
    last_updated = str(payload["last_updated"])

    # skip if the feed hasn't published a new state since the last run
    if _MARKER.exists() and _MARKER.read_text().strip() == last_updated:
        print(f"no new data (last_updated={last_updated}); skipped.")
        return pd.DataFrame()

    df = flatten_status(payload)
    if df.empty:
        print("Feed returned no stations; nothing saved.")
        return df

    ts = df["snapshot"].iloc[0].strftime("%Y%m%dT%H%M%SZ")
    out = config.VELO_DIR / f"status_{ts}.parquet"
    df.to_parquet(out, index=False)
    _MARKER.write_text(last_updated)

    bikes = int(df["num_bikes_available"].fillna(0).sum())
    dry = int((df["num_bikes_available"] == 0).sum())
    print(f"{ts}: {len(df)} stations | {bikes} bikes available | "
          f"{dry} empty stations  -> {out.name}")
    return df


if __name__ == "__main__":
    collect_once()
