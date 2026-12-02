"""Step 1 — one-shot extraction of the *static* foundational datasets.

Downloads and unzips a city's static GTFS package into the folder the analysis
reads from, and — where the city has one — takes a first snapshot of the
bikeshare GBFS feed. Re-run when the operator publishes a version you want to
work from: Tisséo republishes daily (rolling ~5 weeks), IDS JMK weekly (~5
months of validity).

This **replaces the working feed**, unlike `archive_gtfs_static.py`, which only
accumulates versions and never touches what the model is built on. Re-run
`processing/build_static_tables.py` afterwards for Toulouse.

Ostrava is the odd one out: there is no operator-published feed, so two things come
down (`gtfs_static_kind == "netex"`) — the CIS JŘ NeTEx publications, which carry the
timetable and a correct calendar but no coordinates, and a national aggregate, which
supplies the stop coordinates. `processing/netex_to_gtfs.py` combines them into the
GTFS the analysis reads.

Run:
    python scripts/acquisition/download_static.py                 # Toulouse + Vélô
    python scripts/acquisition/download_static.py --city Brno
    python scripts/acquisition/download_static.py --city Ostrava
"""
import argparse
import io
import json
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests

from loadmodel import sources


def _get(url: str) -> requests.Response:
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    return r


def download_gtfs_static(city: sources.CitySources) -> None:
    print(f"Downloading {city.operator} static GTFS ({city.gtfs_static_refresh}) ...")
    if city.gtfs_static_kind in ("loose", "netex"):
        _download_loose(city)
        if city.gtfs_static_kind == "netex":
            _download_netex(city)
        return
    r = _get(city.gtfs_static_url)
    # The zip sits next to the extracted tables, wherever that city keeps them.
    (city.gtfs_static_dir.parent / f"{city.operator}_GTFS.zip").write_bytes(r.content)
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        z.extractall(city.gtfs_static_dir)
        names = z.namelist()
    print(f"  -> extracted {len(names)} tables to {city.gtfs_static_dir}")
    for n in sorted(names):
        print("     -", n)


def _download_loose(city: sources.CitySources) -> None:
    """Fetch a feed published as loose files rather than one zip.

    Lands in `aggregate_dir`, *not* in `gtfs_static_dir`: what comes down covers
    every agency in the country. For Ostrava it supplies only the stop coordinates
    that the NeTEx publication omits — `processing/netex_to_gtfs.py` combines the
    two. Writing it straight into `gtfs_static_dir` would leave the notebook
    reading a national table and silently counting other cities' departures.
    """
    dst = city.aggregate_dir
    assert dst is not None, f"{city.name}: gtfs_static_kind='loose' needs an aggregate dir"
    assert city.gtfs_static_files, f"{city.name}: gtfs_static_kind='loose' needs file names"
    for name in city.gtfs_static_files:
        out = _stream(city.gtfs_static_url + name, dst / name)
        print(f"  -> {name:22s} {out.stat().st_size / 1e6:7.2f} MB")
    print(f"  {len(city.gtfs_static_files)} files in {dst}")


def _download_netex(city: sources.CitySources) -> None:
    """Fetch the NeTEx publications this city's timetable is converted from.

    Lands in `netex_dir` alongside — not instead of — the aggregate downloaded by
    `_download_loose`: the aggregate supplies the stop coordinates that NeTEx omits.
    Together they are the input to `processing/netex_to_gtfs.py`.
    """
    dst = city.netex_dir
    dst.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {len(city.netex_urls)} NeTEx publication(s) ...")
    for url in city.netex_urls:
        out = _stream(url, dst / url.rsplit("/", 1)[-1])
        print(f"  -> {out.name:38s} {out.stat().st_size / 1e6:7.1f} MB")
    print(f"  next: python scripts/processing/netex_to_gtfs.py --city {city.name}")


def _stream(url: str, out: Path, tries: int = 4) -> Path:
    """Download to disk in chunks, skipping what is already complete.

    The national tables run to tens of MB and a plain `requests.get` reading the
    whole body into memory times out on the largest of them. Writing to `.part`
    and renaming only on success means an interrupted run never leaves a
    truncated table behind that the next step would happily parse.
    """
    for attempt in range(tries):
        try:
            with requests.get(url, timeout=(30, 600), stream=True) as r:
                r.raise_for_status()
                # Content-Length counts the bytes *on the wire*. GitHub gzips the
                # .txt tables in transit while `iter_content` hands back the
                # decoded body, so the header only describes what we write to disk
                # when no transfer compression was applied (i.e. the .gz table).
                total = (0 if r.headers.get("Content-Encoding")
                         else int(r.headers.get("Content-Length", 0)))
                if total and out.exists() and out.stat().st_size == total:
                    print(f"     ({out.name}: already complete, skipping)")
                    return out
                part = out.with_suffix(out.suffix + ".part")
                with part.open("wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
                got = part.stat().st_size
                if total and got != total:
                    raise OSError(f"{out.name}: got {got} of {total} bytes")
                if not got:
                    raise OSError(f"{out.name}: empty response")
                part.replace(out)
                return out
        except Exception as e:  # noqa: BLE001
            print(f"     {type(e).__name__}: {e}")
            if attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))
    raise AssertionError("unreachable")


def snapshot_bikeshare(city: sources.CitySources) -> None:
    """GBFS is a discovery document that links to live sub-feeds. We save the
    station_status feed (bikes/docks available) as a timestamped snapshot so a
    demand time series can be built over successive runs."""
    if city.bikeshare_gbfs is None:
        print(f"  ({city.name}: no bikeshare feed configured, skipping)")
        return
    print("Snapshotting bikeshare GBFS ...")
    root = _get(city.bikeshare_gbfs).json()
    feeds = {f["name"]: f["url"]
             for lang in root["data"].values() for f in lang["feeds"]}
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for name in ("station_information", "station_status"):
        if name in feeds:
            payload = _get(feeds[name]).json()
            out = city.bikeshare_dir / f"{name}_{ts}.json"
            out.write_text(json.dumps(payload))
            n = len(payload.get("data", {}).get("stations", []))
            print(f"  -> {name}: {n} stations  ({out.name})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Download a city's static datasets.")
    ap.add_argument("--city", default="Toulouse", choices=tuple(sources.CITIES))
    city = sources.city(ap.parse_args().city).ensure()
    download_gtfs_static(city)
    snapshot_bikeshare(city)
    print("Done.")
