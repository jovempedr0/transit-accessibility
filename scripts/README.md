# Scripts — Toulouse, Brno & Ostrava public transport

Entry points, grouped by pipeline stage. The reusable logic lives in the
`loadmodel/` package at the repo root; these scripts are thin drivers.

```
scripts/
  acquisition/   fetch from outside      download_static, archive_gtfs_static,
                                         collect_gtfs_rt, collect_alerts,
                                         collect_velo, fetch_osm
  processing/    raw -> tidy tables      build_static_tables, build_pop_1km,
                                         netex_to_gtfs,
                                         consolidate_daily, consolidate_velo
  model/         load-model inputs       run_build_zones
  studies/       methodological studies  study_zone_threshold, study_zone_resolution
  services/      unattended collection   server_setup.sh (Linux systemd, both
                                         cities) + *_service.sh (macOS launchd)
  tools/         repo tooling            _make_notebook
```

`studies/` is deliberately separate: those scripts produce the evidence behind
methodological choices (zone resolution, merge threshold), and their CSV outputs
in `results/` are what makes those choices defensible in the report rather than
asserted.

## Sources extracted

| Source (PDF) | What we pull | Feeds which goal |
|---|---|---|
| Tisséo — static **GTFS** | `.txt` tables: routes, stops, trips, stop_times, calendar_dates, shapes | The *scheduled* baseline (planned times, network topology) |
| Tisséo — **GTFS-RT** TripUpdates | live per-stop arrival/departure **delays** | Both — measured reliability + ML training series |
| VélôToulouse — **GBFS** | station bikes/docks availability | Passenger-flow / demand proxy |
| Both cities — **GTFS-RT** Alerts | disruptions: closures, diversions, suspensions | Separates "late" from "not running" in the quality metrics |

Brno (IDS JMK / KORDIS) publishes the mirror image: a **static GTFS** refreshed
weekly (Sunday 12:00, ~5 months of validity) and a realtime feed carrying
**VehiclePositions + Alerts but no TripUpdates** — so there is no ready-made
delay column there; it has to be derived against `stop_times`.

Ostrava (DPO) is the third city, and the awkward one: **no GTFS exists for it at all.**
Neither DPO nor the ODIS coordinator publishes one — `kodis.cz`, `api.dpo.cz` and
`dashboard.dpo.cz` return 404, `opendata.ostrava.cz` has no transport dataset, and the
Mobility Database has no Ostrava entry among 6 365 feeds. Its feed is therefore *built*,
from two sources that each supply what the other lacks:

| | source | why not on its own |
|---|---|---|
| timetable + calendar | **CIS JŘ NeTEx**, `portal.cisjr.cz/pub/netex/` | `<Location/>` is empty — not one coordinate in the publication |
| stop coordinates | national CZ aggregate (CC BY 4.0) | DPO calendar unusable: 26 Jan – 30 Mar 2026 only, 46 % of trips with no active date, best Wednesday 586 trips against a real ~8 000, Sunday above weekday |

`processing/netex_to_gtfs.py` joins them — trams and trolleybuses from
`NeTEx_DrahyMestske.zip`, buses from `NeTEx_VerejnaLinkovaDoprava.zip`, positions by stop
name from the aggregate. It resolves 552 of 554 stops and **fails the run below
`--min-resolved`** rather than emitting a feed with holes, because a missing stop makes
the population around it read as "uncovered" — the same silent failure the truncated OSM
tiles once produced. Name matching disambiguates by distance to the study centre:
without that, `Dolní Lhota` landed 129 km away on a namesake near Brno.

> Stable download URLs for all three cities live in `loadmodel/sources.py`
> (transport.data.gouv.fr + the Tisséo open-data API; `kordis-jmk.cz` for Brno;
> `portal.cisjr.cz` for Ostrava). No API key is required.

### Study-area geometry

`loadmodel/study_area.py` holds each city's NUTS-3 code, recorte centre, radius and
extraction bbox. It exists because the same geometry is needed by `build_pop_1km.py` and
`netex_to_gtfs.py` (which uses the centre to disambiguate stop names), and a city's
population grid and its feed drifting to different extents is a silent, hard-to-spot
error.

### Service window

The accessibility notebooks measure service over a **21-day window (Mon 3 – Sun 23
August 2026)**, not a single day, defined once as `SERVICE_WINDOW` in
`notebooks/src/utils_transport_public.py`. It is the largest day-of-week-balanced span
all three feeds cover simultaneously (15 weekdays, 3 Saturdays, 3 Sundays), and it
brings weekend service — an equity dimension a Wednesday snapshot hides — inside the
measurement. Note this pins Toulouse to the archived `Tisseo_GTFS_20260728_20260831`
feed, since the Tisséo window rolls; see `build_static_tables.py --archive`.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt   # requirements.txt is in the repo root
./.venv/bin/pip install -e .                  # makes `loadmodel` importable everywhere
```

The editable install is what lets every script — at any folder depth — do
`from loadmodel import ...` without `sys.path` manipulation.

## Run

All commands from the **repo root**:

Every acquisition script takes `--city {Toulouse,Brno,Ostrava}` and defaults to
Toulouse.

```bash
.venv/bin/python scripts/acquisition/download_static.py     # 1. download+unzip static GTFS + first Vélô snapshot
.venv/bin/python scripts/processing/build_static_tables.py  # 2. tidy typed Parquet in data/Toulouse/processed/
.venv/bin/python scripts/acquisition/collect_gtfs_rt.py     # 3. one real-time delay snapshot
./scripts/services/run_collector_loop.sh 90                 #    ...or collect every 90s to build the time series

.venv/bin/python scripts/model/run_build_zones.py Toulouse  # 4. traffic-zone system for the load model
```

For the accessibility analysis of a city (inputs to `1_accessibility.ipynb`):

```bash
.venv/bin/python scripts/acquisition/download_static.py --city Ostrava
.venv/bin/python scripts/processing/netex_to_gtfs.py  --city Ostrava  # NeTEx -> GTFS (Ostrava only)
.venv/bin/python scripts/processing/build_pop_1km.py  --city Ostrava  # Eurostat 1 km grid + NUTS
.venv/bin/python scripts/acquisition/fetch_osm.py     --city Ostrava  # pedestrian tiles (Overpass)
```

`fetch_osm.py` replaces `fetch_brno_osm.py` and `fetch_toulouse_osm.py`. It keeps **two
tiling schemes on purpose** — Brno/Ostrava use 0.10° tiles named `walk_tile_{row}_{col}`,
Toulouse a pinned 0.05° grid named `walk_tile_{i}` — because each notebook reconstructs a
tile's bbox from its filename, and renaming would orphan the tiles already cached.
Re-running for Brno or Toulouse should report every tile cached and none fetched.

The static GTFS is a periodic download (a few times/year). The **real value is in
`collect_gtfs_rt.py` run on a schedule** — each snapshot is one Parquet file in
`data/Toulouse/raw/gtfs_rt/`, and their accumulation *is* the dataset for the
delay / travel-time models the PDF proposes.

### ⚠️ Archiving the static GTFS — time-critical

Tisséo republishes the feed **daily at 04:15**, and each version only covers the
**next ~5 weeks**. Every version is therefore ephemeral: miss the day, lose that
timetable. transport.data.gouv.fr archives versions but retains only recent ones.

This matters right now. The feed we built the model on is **summer service**,
~12% lighter than the annual average, while the demand anchors come from the
EMC² survey run **September–February** — term time. Pairing them inflates
saturation on both sides (see `docs/toulouse_network_assessment.md` §2).

`archive_gtfs_static.py` captures every distinct version (deduplicated by content
hash) and counts how many **term-time weekdays** it contains — a feed that merely
crosses 1 September isn't enough; we need a full week to compute a reliable
weekday average.

```bash
./scripts/services/gtfs_archive_service.sh install && ... start   # daily at 08:30
./scripts/services/gtfs_archive_service.sh status                 # any usable feed yet?
./scripts/services/gtfs_archive_service.sh run                    # archive now
```

When `status` reports a feed with ≥ 5 term-time weekdays, swap it in: unzip over
`data/Toulouse/raw/gtfs_static/`, re-run `processing/build_static_tables.py`, and
redo the supply figures. Nothing downstream needs redesigning — the pipeline is
feed-agnostic.

### Durable collection (recommended) — Linux server

Both cities are collected on a dedicated server; see **`docs/deploy_server.md`**.
One entry point installs every timer (RT every 60s, alerts every 5 min, static
archive daily, consolidation daily) for Toulouse and Brno:

```bash
./scripts/services/server_setup.sh install && ./scripts/services/server_setup.sh start
./scripts/services/server_setup.sh status
```

The macOS LaunchAgents below predate the server and are kept for ad-hoc local
runs. **Do not run both at once** — you get two copies of every snapshot under
different timestamps.

### Durable collection on macOS — LaunchAgent

To cover the whole service day unattended (survives logout/reboot), use the
LaunchAgent that runs `collect_gtfs_rt.py` every 60s. Managed via a helper:

```bash
./scripts/services/collector_service.sh start    # load + start (every 60s, all day)
./scripts/services/collector_service.sh status   # loaded? last exit code? last snapshot
./scripts/services/collector_service.sh logs     # tail output / errors
./scripts/services/collector_service.sh count    # how many snapshots so far
./scripts/services/collector_service.sh stop     # stop + unload
```

The agent definition lives at
`~/Library/LaunchAgents/com.toulouse.gtfsrt.collector.plist`; logs go to
`data/Toulouse/collector.out.log` / `.err.log`. Aim to cover all 24 service
hours — check the coverage cell in `analysis.ipynb` (§4c).

> If macOS ever blocks writes (TCC on `~/Documents`), grant **Full Disk Access**
> to `/bin/bash` or move the project outside `~/Documents`. Verified working here.

#### Daily cut (keeps the raw folder small)

A second LaunchAgent (`com.toulouse.gtfsrt.consolidate`, runs 00:30 daily) merges
each completed **local day (00:00–23:59 Europe/Paris)** into one
`data/Toulouse/gtfs_rt_daily/trip_updates_YYYYMMDD.parquet` and deletes the sources.
The current local day is never touched. Run it on demand with:

```bash
./scripts/services/collector_service.sh consolidate                      # completed days only
.venv/bin/python scripts/processing/consolidate_daily.py --dry-run      # preview, delete nothing
```

The notebook reads consolidated days **and** today's live snapshots, so the daily
cut is transparent to analysis.

Consolidation also **collapses rows identical in everything but
`feed_timestamp`, keeping the earliest**. Toulouse re-publishes the same
prediction per (trip, stop) every minute until it changes — measured on a real
day, 84% of rows are exact repeats, so this takes the year from ~82 GB to ~11 GB
while leaving prediction evolution fully reconstructible. Brno is unaffected
(every position fix genuinely differs). `--raw` keeps every tick verbatim.

### Ad-hoc collection (foreground, tied to the terminal)

```bash
./scripts/services/run_collector_loop.sh 90      # collect every 90s until Ctrl-C
```

## Outputs

```
data/Toulouse/raw/gtfs_static/    unzipped .txt GTFS tables (as published)
data/Toulouse/raw/gtfs_rt/        trip_updates_<UTC>.parquet   (one per collection tick)
data/<City>/raw/gtfs_rt_alerts/   alerts_<UTC>.parquet         (one per *distinct* alert state)
data/Brno/raw/gtfs_rt/            vehicle_positions_<UTC>.parquet
data/Toulouse/raw/velotoulouse/   station_status_<UTC>.json    (one per snapshot)
data/Toulouse/processed/          routes/stops/trips/stop_times/calendar_dates.parquet
                                  scheduled_stop_times.parquet  (join-ready, ~823k rows)
                                  zones.parquet, cell_zone.parquet  (load model)
```

## Notes on this feed (verified against live data)

- **`calendar.txt` is empty** — Tisséo encodes every service day in
  `calendar_dates.txt`. Use that table for service-date logic.
- GTFS-RT provides **TripUpdates (delays)**, not VehiclePositions. Service
  **alerts** are a separate feed (`TISSEO_GTFS_RT_ALERTS` in `loadmodel/sources.py`).
- Network snapshot at extraction: 123 routes (2 metro, 1 tram, 1 cable car,
  119 bus), 35,449 trips, 5,750 stops, 462 Vélô stations.

## Next step (measuring reliability)

Join a real-time snapshot's `arrival_delay` back onto `scheduled_stop_times`
(`trip_id` + `stop_id`) to compute on-time performance per route/stop/hour —
the descriptive service-quality index, and the label column for the predictive
models.
