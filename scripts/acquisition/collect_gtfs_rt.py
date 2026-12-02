"""Step 2 — the core extractor: GTFS-Realtime collector (Toulouse and Brno).

Each run fetches the city's GTFS-RT feed and flattens it into one tidy row per
observation, then appends a timestamped Parquet snapshot. Run it on a schedule
(every 1-2 min) to accumulate the time series that feeds both the descriptive
reliability analysis and the predictive delay / travel-time models.

**The two cities publish different entity types**, and the flattening differs
accordingly — see `loadmodel.sources.CitySources.gtfs_rt_kind`:

Toulouse (Tisséo) — TripUpdates, one row per stop_time_update:
    feed_timestamp   : UTC datetime of the feed header
    trip_id, route_id, direction_id, start_date, start_time
    stop_id, stop_sequence
    arrival_delay, departure_delay   : seconds (positive = late)
    arrival_time, departure_time     : POSIX seconds if provided
    schedule_relationship

Brno (KORDIS/IDS JMK) — VehiclePositions, one row per vehicle:
    feed_timestamp
    trip_id, route_id, start_date, start_time
    vehicle_id, vehicle_label
    latitude, longitude, bearing, speed
    stop_id, current_stop_sequence, current_status
    vehicle_timestamp : POSIX seconds of the fix itself (may lag the header)

There is no delay column for Brno: the feed carries none. Reliability there has
to be derived by joining `stop_id` + `vehicle_timestamp` against the scheduled
`stop_times`, which is a processing step, not a collection one.

Run:
    python scripts/acquisition/collect_gtfs_rt.py                 # Toulouse
    python scripts/acquisition/collect_gtfs_rt.py --city Brno
"""
import argparse
from datetime import datetime, timezone

import pandas as pd
import requests
from google.transit import gtfs_realtime_pb2

from loadmodel import sources


def fetch_feed(url: str) -> gtfs_realtime_pb2.FeedMessage:
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(r.content)
    return feed


def _feed_ts(feed: gtfs_realtime_pb2.FeedMessage) -> datetime:
    return datetime.fromtimestamp(feed.header.timestamp, tz=timezone.utc)


def flatten_trip_updates(feed: gtfs_realtime_pb2.FeedMessage) -> pd.DataFrame:
    feed_ts = _feed_ts(feed)
    rows = []
    for ent in feed.entity:
        if not ent.HasField("trip_update"):
            continue
        tu = ent.trip_update
        t = tu.trip
        for stu in tu.stop_time_update:
            rows.append({
                "feed_timestamp": feed_ts,
                "trip_id": t.trip_id,
                "route_id": t.route_id,
                "direction_id": t.direction_id if t.HasField("direction_id") else None,
                "start_date": t.start_date or None,
                "start_time": t.start_time or None,
                "stop_id": stu.stop_id,
                "stop_sequence": stu.stop_sequence if stu.HasField("stop_sequence") else None,
                "arrival_delay": stu.arrival.delay if stu.HasField("arrival") else None,
                "arrival_time": stu.arrival.time if stu.HasField("arrival") else None,
                "departure_delay": stu.departure.delay if stu.HasField("departure") else None,
                "departure_time": stu.departure.time if stu.HasField("departure") else None,
                "schedule_relationship": stu.schedule_relationship,
            })
    return pd.DataFrame(rows)


def flatten_vehicle_positions(feed: gtfs_realtime_pb2.FeedMessage) -> pd.DataFrame:
    """One row per vehicle fix.

    Every field is guarded with HasField: the IDS JMK feed omits route_id on most
    entities and drops `position` entirely on vehicles that have just started, so
    reading them unguarded would silently record protobuf defaults (0.0 lat/lon
    in the Gulf of Guinea) as if they were real fixes.
    """
    feed_ts = _feed_ts(feed)
    rows = []
    for ent in feed.entity:
        if not ent.HasField("vehicle"):
            continue
        v = ent.vehicle
        pos = v.position if v.HasField("position") else None
        rows.append({
            "feed_timestamp": feed_ts,
            "trip_id": v.trip.trip_id or None,
            "route_id": v.trip.route_id or None,
            "start_date": v.trip.start_date or None,
            "start_time": v.trip.start_time or None,
            "vehicle_id": v.vehicle.id or None,
            "vehicle_label": v.vehicle.label or None,
            "latitude": pos.latitude if pos is not None else None,
            "longitude": pos.longitude if pos is not None else None,
            "bearing": pos.bearing if pos is not None and pos.HasField("bearing") else None,
            "speed": pos.speed if pos is not None and pos.HasField("speed") else None,
            "stop_id": v.stop_id or None,
            "current_stop_sequence": (v.current_stop_sequence
                                      if v.HasField("current_stop_sequence") else None),
            "current_status": v.current_status,
            "vehicle_timestamp": v.timestamp or None,
        })
    return pd.DataFrame(rows)


_FLATTEN = {
    "trip_updates": flatten_trip_updates,
    "vehicle_positions": flatten_vehicle_positions,
}


def _summarise(city: sources.CitySources, df: pd.DataFrame) -> str:
    if city.gtfs_rt_kind == "trip_updates":
        late = (df["arrival_delay"].fillna(0) > 60).mean() * 100
        return (f"{len(df):5d} stop-updates | {df['trip_id'].nunique()} trips | "
                f"median delay {df['arrival_delay'].median():.0f}s | {late:.1f}% >1min late")
    located = df["latitude"].notna().sum()
    return (f"{len(df):5d} vehicles | {df['trip_id'].nunique()} trips | "
            f"{located} with a position fix")


def collect_once(city_name: str = "Toulouse") -> pd.DataFrame:
    city = sources.city(city_name)
    if city.gtfs_rt_url is None:
        raise SystemExit(f"{city.name} has no realtime feed configured")
    city.ensure()

    feed = fetch_feed(city.gtfs_rt_url)
    df = _FLATTEN[city.gtfs_rt_kind](feed)
    if df.empty:
        print(f"{city.name}: feed returned no {city.gtfs_rt_kind}; nothing saved.")
        return df

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = city.gtfs_rt_dir / f"{city.rt_prefix}{ts}.parquet"
    df.to_parquet(out, index=False)
    print(f"{ts} [{city.name}]: {_summarise(city, df)}  -> {out.name}")
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Collect one GTFS-RT snapshot.")
    ap.add_argument("--city", default="Toulouse", choices=tuple(sources.CITIES),
                    help="which city's feed to collect (default: Toulouse)")
    collect_once(ap.parse_args().city)
