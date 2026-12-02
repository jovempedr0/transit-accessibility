"""Service alerts collector — the disruption record behind the quality metrics.

Delays alone cannot tell "the bus was 8 minutes late" apart from "the line was
diverted for roadworks" or "the metro was suspended". Alerts carry that, and
they are as ephemeral as everything else in GTFS-RT: an alert that expired
yesterday is not retrievable today. Collecting them is cheap; not collecting
them is irreversible.

Written **only when the content changes.** Alerts move on the scale of hours,
not seconds, so a timestamped snapshot per tick would be thousands of identical
copies a day. Each run hashes the flattened alert set and skips the write if it
matches the last one — the same content-dedup idea as `archive_gtfs_static.py`.
The result is one file per distinct disruption state, which is exactly what an
analysis wants to join against.

Where the feed lives differs by city, and `sources.CitySources.alerts_in_rt_feed`
carries that: Toulouse publishes a separate Alert.pb endpoint, Brno bundles
alerts into the same `.dat` as the vehicle positions (so this costs no extra
request there beyond the one this script makes).

One row per (alert, informed entity): an alert naming 12 stops becomes 12 rows,
which is the shape a join against routes/stops needs.

Run:
    python scripts/acquisition/collect_alerts.py                 # Toulouse
    python scripts/acquisition/collect_alerts.py --city Brno
"""
import argparse
import hashlib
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


def _translated(field) -> str | None:
    """First translation of a TranslatedString, or None.

    Language coverage differs between the two feeds (cs in Brno, fr in Toulouse)
    and neither is guaranteed to fill every text field, so we take what is there
    rather than asking for a language that may not exist.
    """
    if not field.translation:
        return None
    return field.translation[0].text or None


def flatten_alerts(feed: gtfs_realtime_pb2.FeedMessage) -> pd.DataFrame:
    feed_ts = datetime.fromtimestamp(feed.header.timestamp, tz=timezone.utc)
    rows = []
    for ent in feed.entity:
        if not ent.HasField("alert"):
            continue
        a = ent.alert
        # An alert may declare several active periods; keep the enclosing bounds
        # rather than exploding rows, since the informed entities already do that.
        starts = [p.start for p in a.active_period if p.HasField("start")]
        ends = [p.end for p in a.active_period if p.HasField("end")]
        base = {
            "feed_timestamp": feed_ts,
            "alert_id": ent.id,
            "cause": a.cause,
            "effect": a.effect,
            "header_text": _translated(a.header_text),
            "description_text": _translated(a.description_text),
            "url": _translated(a.url),
            "active_start": min(starts) if starts else None,
            "active_end": max(ends) if ends else None,
            "n_active_periods": len(a.active_period),
        }
        if not a.informed_entity:
            rows.append({**base, "agency_id": None, "route_id": None,
                         "stop_id": None, "trip_id": None})
            continue
        for ie in a.informed_entity:
            rows.append({
                **base,
                "agency_id": ie.agency_id or None,
                "route_id": ie.route_id or None,
                "stop_id": ie.stop_id or None,
                "trip_id": ie.trip.trip_id or None,
            })
    return pd.DataFrame(rows)


def _content_digest(df: pd.DataFrame) -> str:
    """Hash of the alert content, ignoring when we happened to observe it.

    `feed_timestamp` ticks on every fetch even when nothing changed, so it has to
    be excluded or the dedup would never fire.
    """
    cols = [c for c in df.columns if c != "feed_timestamp"]
    payload = df[cols].sort_values(cols, na_position="first").to_csv(index=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def collect_once(city_name: str = "Toulouse") -> pd.DataFrame:
    city = sources.city(city_name)
    if city.gtfs_rt_alerts_url is None:
        raise SystemExit(f"{city.name} has no alerts feed configured")
    city.ensure()

    feed = fetch_feed(city.gtfs_rt_alerts_url)
    df = flatten_alerts(feed)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    marker = city.alerts_dir / "_last_digest.txt"

    if df.empty:
        # An empty alert set is itself a state worth recording once: it marks the
        # end of a disruption. Recorded via the digest, not a file full of nothing.
        digest = "empty"
    else:
        digest = _content_digest(df)

    if marker.exists() and marker.read_text().strip() == digest:
        print(f"{ts} [{city.name}]: {len(df)} alert row(s), unchanged — nothing saved")
        return df

    marker.write_text(digest)
    if df.empty:
        print(f"{ts} [{city.name}]: alert set is now empty (state recorded)")
        return df

    out = city.alerts_dir / f"alerts_{ts}.parquet"
    df.to_parquet(out, index=False)
    print(f"{ts} [{city.name}]: {df['alert_id'].nunique()} alert(s), "
          f"{len(df)} informed-entity row(s)  -> {out.name}")
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Collect service alerts when they change.")
    ap.add_argument("--city", default="Toulouse", choices=tuple(sources.CITIES))
    collect_once(ap.parse_args().city)
