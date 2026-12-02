"""Generator for analysis.ipynb — run once to (re)create the notebook."""
import json
from pathlib import Path

def md(*lines): return {"cell_type": "markdown", "metadata": {}, "source": _src(lines)}
def code(*lines): return {"cell_type": "code", "metadata": {}, "execution_count": None,
                          "outputs": [], "source": _src(lines)}
def _src(lines):
    text = "\n".join(lines)
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + [parts[-1]]

cells = []

cells.append(md(
"# Toulouse Public Transport — Data Exploration",
"",
"Reads every extracted dataset (Tisséo static **GTFS**, Tisséo **GTFS-RT** delay",
"snapshots, **VélôToulouse** GBFS snapshots), assembles structured tables, and",
"provides a **data dictionary** for conducting descriptive & predictive analyses.",
"",
"Run top-to-bottom. Re-run after each new `collect_gtfs_rt.py` tick to pick up",
"fresh real-time snapshots.",
"",
"> **Snapshot** — a single capture of a live feed at one instant. The real-time",
"> feeds (GTFS-RT delays, VélôToulouse) have no history, so `collect_gtfs_rt.py`",
"> and `download_static.py` save one timestamped file per fetch. Each file is a",
"> *snapshot*; stacking successive snapshots is what reconstructs the time series",
"> used for reliability metrics and predictive modeling. More snapshots = more",
"> statistically stable results.",
))

# ---------------------------------------------------------------- setup
cells.append(md("## 0. Setup & paths"))
cells.append(code(
"import glob, json",
"from pathlib import Path",
"import pandas as pd",
"",
"pd.set_option('display.max_columns', 60)",
"pd.set_option('display.width', 160)",
"",
"ROOT = Path.cwd().parent if Path.cwd().name == 'scripts' else Path.cwd()",
"RAW = ROOT / 'data' / 'raw'",
"PROCESSED = ROOT / 'data' / 'processed'",
"GTFS_STATIC = RAW / 'gtfs_static'",
"GTFS_RT = RAW / 'gtfs_rt'                  # current-day per-minute snapshots",
"RT_DAILY = ROOT / 'data' / 'gtfs_rt_daily'  # consolidated one-file-per-past-day",
"VELO = RAW / 'velotoulouse'",
"print('ROOT =', ROOT)",
"assert PROCESSED.exists(), 'Run build_static_tables.py first.'",
))
cells.append(code(
"# Current data inventory feeding this analysis",
"rt_snaps = sorted(GTFS_RT.glob('trip_updates_*.parquet'))   # today (per-minute)",
"rt_days = sorted(RT_DAILY.glob('trip_updates_*.parquet'))   # past days (consolidated)",
"velo_snaps = sorted(VELO.glob('station_status_*.json'))",
"rt_files = rt_days + rt_snaps",
"rt_rows = sum(pd.read_parquet(f, columns=['trip_id']).shape[0] for f in rt_files)",
"rt_bytes = sum(f.stat().st_size for f in rt_files)",
"print(f'GTFS-RT: {len(rt_days)} consolidated day(s) + {len(rt_snaps)} live snapshot(s)  |  '",
"      f'{rt_rows:>9,} rows  |  {rt_bytes/1e6:6.2f} MB')",
"print(f'VeloToulouse snapshots: {len(velo_snaps)}')",
"if rt_snaps:",
"    span = pd.to_datetime([rt_snaps[0].stem[-16:], rt_snaps[-1].stem[-16:]], format='%Y%m%dT%H%M%SZ', utc=True)",
"    print(f'today live span: {span[0]}  ->  {span[1]}  ({(span[1]-span[0]).total_seconds()/3600:.1f} h)')",
"if not rt_files:",
"    print('NOTE: no snapshots yet - start scripts/collector_service.sh start')",
))

# ---------------------------------------------------------------- static
cells.append(md(
"## 1. Static GTFS — the scheduled network",
"",
"Typed Parquet produced by `build_static_tables.py`. These describe the *planned*",
"service: what runs, where, and at what time.",
))
cells.append(code(
"routes         = pd.read_parquet(PROCESSED / 'routes.parquet')",
"stops          = pd.read_parquet(PROCESSED / 'stops.parquet')",
"trips          = pd.read_parquet(PROCESSED / 'trips.parquet')",
"stop_times     = pd.read_parquet(PROCESSED / 'stop_times.parquet')",
"calendar_dates = pd.read_parquet(PROCESSED / 'calendar_dates.parquet')",
"scheduled      = pd.read_parquet(PROCESSED / 'scheduled_stop_times.parquet')",
"",
"for name, df in [('routes', routes), ('stops', stops), ('trips', trips),",
"                 ('stop_times', stop_times), ('calendar_dates', calendar_dates),",
"                 ('scheduled_stop_times', scheduled)]:",
"    print(f'{name:22s} {df.shape[0]:>10,} rows x {df.shape[1]} cols')",
))
cells.append(code(
"# Network at a glance",
"print('Routes by mode:')",
"print(routes['mode'].value_counts().to_string())",
"print('\\nService date coverage:', calendar_dates['date'].min(), '->', calendar_dates['date'].max())",
"routes.head()",
))

# ---------------------------------------------------------------- static frequency
cells.append(md(
"## 1b. Service frequency & headways (planned, from the timetable)",
"",
"Pure static analysis of the **planned timetable** (what should run — no delays;",
"delays live in the RT sections). Available **now**, no collection needed. Answers",
"'how often does each line run, and when?' using a representative full-service",
"weekday (the date in the feed with the most scheduled trips). The exact feed",
"validity window and the analysed date are printed by the cell below.",
"",
"> Note: the downloaded feed covers a **summer period**, when service is reduced —",
"> the figures reflect summer 2026, not a school-year timetable. Metrics:",
"",
"- **departures/hour** per route (frequency)",
"- **headway** ≈ 60 / departures-per-hour (minutes between vehicles)",
"- **service span** (first → last departure) and **trips/day** per route.",
"",
"GTFS clock can exceed 24:00 for after-midnight trips, so hours run e.g. 4h → 26h.",
))
cells.append(code(
"# Reference day = busiest service date = a representative full weekday",
"trips_per_service = trips.groupby('service_id').size().rename('n')",
"date_trips = (calendar_dates.merge(trips_per_service, on='service_id')",
"                            .groupby('date')['n'].sum())",
"REF_DATE = date_trips.idxmax()",
"active = set(calendar_dates.loc[calendar_dates['date'] == REF_DATE, 'service_id'])",
"sched_day = scheduled[scheduled['service_id'].isin(active)]",
"# each trip's departure = its earliest scheduled stop of the day",
"trip_start = (sched_day.groupby(['trip_id', 'route_short_name', 'mode'])['arrival_td']",
"                       .min().reset_index())",
"trip_start['dep_hour'] = (trip_start['arrival_td'].dt.total_seconds() // 3600).astype(int)",
"",
"valid_from = pd.to_datetime(calendar_dates['date'].min(), format='%Y%m%d')",
"valid_to = pd.to_datetime(calendar_dates['date'].max(), format='%Y%m%d')",
"ref = pd.to_datetime(REF_DATE, format='%Y%m%d')",
"zp = RAW / 'Tisseo_GTFS.zip'",
"dl = pd.Timestamp(zp.stat().st_mtime, unit='s').strftime('%Y-%m-%d') if zp.exists() else 'n/a'",
"print('PLANNED timetable - what SHOULD run (no delays; delays are the RT part).')",
"print(f'  feed downloaded : {dl}')",
"print(f'  feed valid for  : {valid_from:%Y-%m-%d} -> {valid_to:%Y-%m-%d}  (a summer period - service is reduced)')",
"print(f'  day analysed    : {ref:%A} {ref:%Y-%m-%d}  = busiest date = representative full weekday')",
"print(f'  -> {len(trip_start):,} planned trips on {trip_start[\"route_short_name\"].nunique()} routes that day')",
))
cells.append(code(
"# Frequency heatmap: departures per route per hour (top routes by daily trips)",
"pivot = (trip_start.groupby(['mode', 'route_short_name', 'dep_hour']).size()",
"                   .rename('departures').reset_index()",
"                   .pivot_table(index=['mode', 'route_short_name'],",
"                                columns='dep_hour', values='departures', fill_value=0))",
"# make the hour axis continuous (fill closed hours with 0 instead of dropping them)",
"all_hours = range(int(pivot.columns.min()), int(pivot.columns.max()) + 1)",
"pivot = pivot.reindex(columns=all_hours, fill_value=0)",
"# label columns as HH:MM for presentation ('+1' = after midnight, next day)",
"pivot.columns = [f\"{h % 24:02d}:00\" + (' +1' if h >= 24 else '') for h in pivot.columns]",
"TOP_N = None   # how many routes to show; None = ALL routes (set e.g. 15 for slides)",
"ranked = pivot.loc[pivot.sum(axis=1).sort_values(ascending=False).index]",
"top = (ranked if TOP_N is None else ranked.head(TOP_N))",
"top = top.sort_index(level='route_short_name')   # order rows alphabetically by line",
"print(f'Departures per hour for {len(top)} routes '",
"      f'(cols = departure time; +1 = after midnight):')",
"top.style.background_gradient(cmap='YlOrRd', axis=None).format('{:.0f}')",
))
cells.append(code(
"# Per-route service summary: trips/day, span, typical peak headway",
"def _hhmm(td):",
"    m = int(td.total_seconds() // 60); return f'{m//60:02d}:{m%60:02d}'",
"",
"svc = (trip_start.groupby(['mode', 'route_short_name'])",
"          .agg(trips_day=('trip_id', 'size'),",
"               first_dep=('arrival_td', 'min'),",
"               last_dep=('arrival_td', 'max')).reset_index())",
"svc['span_h'] = ((svc['last_dep'] - svc['first_dep']).dt.total_seconds() / 3600).round(1)",
"# peak headway: avg departures/hour over 7,8,17,18h -> minutes between vehicles",
"peak = trip_start[trip_start['dep_hour'].isin([7, 8, 17, 18])]",
"peak_per_h = peak.groupby('route_short_name').size() / 4",
"svc['peak_headway_min'] = svc['route_short_name'].map(60 / peak_per_h).round(1)",
"svc['first_dep'] = svc['first_dep'].apply(_hhmm)",
"svc['last_dep'] = svc['last_dep'].apply(_hhmm)",
"svc = svc.sort_values('trips_day', ascending=False)",
"print('Most-served routes (peak_headway_min = mins between vehicles at rush hour):')",
"svc.head(20)",
))

# ---------------------------------------------------------------- realtime
cells.append(md(
"## 2. GTFS-RT — measured delays (time series)",
"",
"Loads the full delay time series into `rt`: past days come from the **daily",
"consolidated** files (`data/gtfs_rt_daily/`, one per day, produced by the 03:15",
"cut) and today's data from the **live per-minute** snapshots",
"(`data/raw/gtfs_rt/`). As the collector runs, `rt` grows into the training set",
"for the predictive models.",
))
cells.append(code(
"# past days (consolidated) + today (live snapshots)",
"rt_files = sorted(RT_DAILY.glob('trip_updates_*.parquet')) + \\",
"           sorted(GTFS_RT.glob('trip_updates_*.parquet'))",
"print(f'{len(rt_files)} RT file(s) found')",
"if rt_files:",
"    rt = pd.concat((pd.read_parquet(f) for f in rt_files), ignore_index=True)",
"    rt['feed_timestamp'] = pd.to_datetime(rt['feed_timestamp'], utc=True)",
"    # arrival_time/departure_time are POSIX epoch seconds -> real datetimes.",
"    # (Local time = Europe/Paris; static arrival_time stays a HH:MM:SS string",
"    #  because GTFS clocks can exceed 24:00 for after-midnight trips.)",
"    for col in ['arrival_time', 'departure_time']:",
"        dt = pd.to_datetime(rt[col], unit='s', utc=True)",
"        rt[col.replace('_time', '_dt')] = dt.dt.tz_convert('Europe/Paris')",
"    print(f'{len(rt):,} stop-update rows | {rt[\"feed_timestamp\"].nunique()} distinct feeds')",
"    print('window:', rt['feed_timestamp'].min(), '->', rt['feed_timestamp'].max())",
"else:",
"    rt = pd.DataFrame()",
"    print('No snapshots yet. Run:  ./run_collector_loop.sh 90')",
"# arrival_dt/departure_dt are the human-readable predicted times (Europe/Paris)",
"rt[['feed_timestamp','trip_id','route_id','stop_id','arrival_delay','arrival_time','arrival_dt']].head() if not rt.empty else rt",
))
cells.append(code(
"# Delay distribution (seconds; positive = late)",
"if not rt.empty:",
"    display(rt['arrival_delay'].describe())",
"    late = (rt['arrival_delay'].fillna(0) > 60).mean() * 100",
"    print(f'{late:.1f}% of stop-updates are >1 min late')",
))

# ---------------------------------------------------------------- velo
cells.append(md(
"## 3. VélôToulouse — bike-share availability (demand proxy)",
"",
"Joins each `station_status` snapshot with the static `station_information`",
"(name, coordinates, capacity) into one long table `velo`.",
))
cells.append(code(
"def load_velo():",
"    info_files = sorted(glob.glob(str(VELO / 'station_information_*.json')))",
"    status_files = sorted(glob.glob(str(VELO / 'station_status_*.json')))",
"    if not status_files:",
"        return pd.DataFrame()",
"    info = pd.json_normalize(json.load(open(info_files[-1]))['data']['stations'])",
"    info = info[['station_id', 'name', 'lat', 'lon', 'capacity']]",
"    frames = []",
"    for f in status_files:",
"        d = json.load(open(f))",
"        s = pd.json_normalize(d['data']['stations'])",
"        s['snapshot'] = pd.to_datetime(d['last_updated'], unit='s', utc=True)",
"        frames.append(s)",
"    status = pd.concat(frames, ignore_index=True)",
"    return status.merge(info, on='station_id', how='left')",
"",
"velo = load_velo()",
"if not velo.empty:",
"    print(f'{len(velo):,} rows | {velo[\"station_id\"].nunique()} stations | {velo[\"snapshot\"].nunique()} snapshot(s)')",
"    velo['occupancy'] = velo['num_bikes_available'] / velo['capacity'].replace(0, pd.NA)",
"velo.head()",
))

# ---------------------------------------------------------------- joined analysis table
cells.append(md(
"## 4. Structured analysis table: schedule × realtime",
"",
"The key join for **service-quality / reliability**: attach each live",
"`arrival_delay` back onto the scheduled stop (`trip_id` + `stop_id`), bringing in",
"route, mode, stop name and coordinates. This `perf` table is the analysis base —",
"and its `arrival_delay` is the label column for delay/travel-time models.",
))
cells.append(code(
"if not rt.empty:",
"    keys = ['trip_id', 'stop_id']",
"    perf = (rt.merge(",
"                scheduled[['trip_id', 'stop_id', 'stop_sequence', 'arrival_time',",
"                           'route_short_name', 'mode', 'stop_name',",
"                           'stop_lat', 'stop_lon', 'direction_id', 'trip_headsign']],",
"                on=keys, how='left', suffixes=('', '_sched')))",
"    perf['hour'] = perf['feed_timestamp'].dt.hour",
"    perf['delay_min'] = perf['arrival_delay'] / 60",
"    print(f'perf: {len(perf):,} rows, {perf[\"route_short_name\"].notna().mean()*100:.0f}% matched to schedule')",
"    display(perf[['feed_timestamp', 'route_short_name', 'mode', 'stop_name',",
"                  'stop_sequence', 'arrival_time_sched', 'arrival_dt',",
"                  'arrival_delay', 'delay_min']].head())",
"else:",
"    perf = pd.DataFrame()",
"    print('Collect some RT snapshots first (section 2).')",
))
cells.append(code(
"# Example descriptive cut: mean delay & on-time rate by mode",
"if not perf.empty:",
"    agg = (perf.groupby('mode')",
"               .agg(observations=('arrival_delay', 'size'),",
"                    mean_delay_s=('arrival_delay', 'mean'),",
"                    median_delay_s=('arrival_delay', 'median'),",
"                    pct_late_1min=('arrival_delay', lambda s: (s.fillna(0) > 60).mean() * 100))",
"               .round(1).sort_values('observations', ascending=False))",
"    display(agg)",
))
cells.append(code(
"# Example: worst routes right now (needs a few snapshots for a stable picture)",
"if not perf.empty:",
"    by_route = (perf.groupby(['route_short_name', 'mode'])",
"                    .agg(obs=('arrival_delay', 'size'),",
"                         mean_delay_s=('arrival_delay', 'mean'))",
"                    .query('obs >= 20').round(1)",
"                    .sort_values('mean_delay_s', ascending=False).head(15))",
"    display(by_route)",
))

# ---------------------------------------------------------------- reliability metric
cells.append(md(
"## 4b. Reliability metric (de-duplicated)",
"",
"`by_route` above counts **raw feed rows**, so a stop that lingers many snapshots",
"is over-weighted. For an honest service-quality number we first collapse each",
"scheduled stop event `(trip_id, stop_id)` to a **single observation** (its last",
"reported delay), then aggregate per route.",
"",
"Punctuality follows the common transit rule: **on-time = not more than 1 min",
"early and not more than 5 min late** (`-60s <= delay <= +300s`).",
))
cells.append(code(
"EARLY_S, LATE_S = -60, 300   # punctuality window (edit to your standard)",
"",
"if not perf.empty:",
"    # one row per scheduled stop event = latest observation of it",
"    events = (perf.sort_values('feed_timestamp')",
"                  .drop_duplicates(['trip_id', 'stop_id'], keep='last')",
"                  .copy())",
"    d = events['arrival_delay']",
"    events['status'] = pd.cut(d, bins=[-10**9, EARLY_S, LATE_S, 10**9],",
"                              labels=['early', 'on_time', 'late'])",
"    print(f'{len(events):,} distinct stop events '",
"          f'(from {len(perf):,} raw rows across {rt[\"feed_timestamp\"].nunique()} snapshots)')",
"    display(events['status'].value_counts(normalize=True).mul(100).round(1).rename('pct'))",
"else:",
"    events = pd.DataFrame()",
))
cells.append(code(
"# Official per-route reliability table (sorted worst on-time first)",
"if not events.empty:",
"    route_reliability = (events.groupby(['route_short_name', 'mode'])",
"        .agg(n_stop_events=('arrival_delay', 'size'),",
"             n_trips=('trip_id', 'nunique'),",
"             mean_delay_s=('arrival_delay', 'mean'),",
"             median_delay_s=('arrival_delay', 'median'),",
"             p90_delay_s=('arrival_delay', lambda s: s.quantile(0.9)),",
"             pct_on_time=('status', lambda s: (s == 'on_time').mean() * 100),",
"             pct_late=('status', lambda s: (s == 'late').mean() * 100))",
"        .query('n_stop_events >= 20').round(1)",
"        .sort_values('pct_on_time'))",
"    display(route_reliability.head(15))",
))

# ---------------------------------------------------------------- sample size / confidence
cells.append(md(
"## 4c. How much to trust each route — sample size & confidence",
"",
"A `pct_on_time` from few observations is noise. Instead of a magic `n >= 20`",
"cut-off, quantify the uncertainty of each route and keep rows whose estimate is",
"actually precise enough.",
"",
"**1. Effective sample size = distinct trips, not feed rows.** GTFS-RT",
"observations are *not* independent: the same stop repeats every snapshot, and",
"all stops of one trip move together. So a route's real sample size is",
"`n_trips`, not `n_stop_events`. We compute the confidence interval on `n_trips`.",
"",
"**2. Margin of error of a proportion** (95%): `MoE ≈ 1.96·√(p(1−p)/n)`.",
"Worst case (p=0.5): n=20 → ±22pp · n=100 → ±10pp · n=385 → ±5pp. Comparing two",
"routes reliably usually needs **n_trips ≥ ~30–100** (accumulated over snapshots).",
"",
"**3. Wilson score interval** — used below instead of the normal approximation",
"because it stays valid for small n and proportions near 0 or 1.",
"",
"**4. Data-driven filter** — keep a route only when its CI is narrow enough",
"(`ci_width_pp ≤ MAX_CI_WIDTH_PP`). This self-adjusts: today almost nothing",
"passes; after hours of collection the reliable set grows on its own.",
"",
"> ⚠️ **Read the passing count with the threshold in mind.** It is very sensitive",
"> to `MAX_CI_WIDTH_PP`, because the Wilson interval shrinks near 100% on-time — a",
"> route at 98% over ~10 trips has CI `[70%, 100%]` (width ≈ 30pp), which is *not*",
"> actually precise. With a single snapshot:",
"> ",
"> | `MAX_CI_WIDTH_PP` | routes passing |",
"> |---|---|",
"> | 30pp (loose, ±15pp) | 26 of 48 |",
"> | **20pp (default, ±10pp)** | 4 |",
"> | 15pp (strict, ±7.5pp) | 1 |",
"> | 10pp | 0 |",
"> ",
"> So a big passing count on 1 snapshot means the threshold is loose, **not** that",
"> the data is rich. `20pp` is a reasonable default; the set fills in as you",
"> accumulate trips across days/hours.",
))
cells.append(code(
"import numpy as np",
"",
"def wilson_ci(p, n, z=1.96):",
"    \"\"\"95% Wilson score interval for a proportion p seen over n samples.\"\"\"",
"    if not n:",
"        return np.nan, np.nan",
"    denom = 1 + z**2 / n",
"    centre = (p + z**2 / (2*n)) / denom",
"    half = (z * np.sqrt(p*(1-p)/n + z**2 / (4*n**2))) / denom",
"    return (centre - half) * 100, (centre + half) * 100",
"",
"if not events.empty:",
"    rr = route_reliability.copy()",
"    # effective n = distinct trips; proportion = pct_on_time",
"    ci = [wilson_ci(row.pct_on_time / 100, row.n_trips) for row in rr.itertuples()]",
"    rr[['ci_low', 'ci_high']] = np.round(ci, 1)",
"    rr['ci_width_pp'] = (rr['ci_high'] - rr['ci_low']).round(1)",
"    display(rr[['n_trips', 'pct_on_time', 'ci_low', 'ci_high', 'ci_width_pp',",
"               'median_delay_s']].head(15))",
))
cells.append(code(
"# Keep only routes precise enough to compare, then rank",
"MAX_CI_WIDTH_PP = 20   # max acceptable CI width (=+-10pp); lower = stricter",
"MIN_TRIPS = 5          # hard floor while the series is still small",
"",
"if not events.empty:",
"    reliable = (rr.query('n_trips >= @MIN_TRIPS and ci_width_pp <= @MAX_CI_WIDTH_PP')",
"                  .sort_values('pct_on_time'))",
"    print(f'{len(reliable)} of {len(rr)} routes are precise enough '",
"          f'(CI width <= {MAX_CI_WIDTH_PP}pp).')",
"    if reliable.empty:",
"        print('None yet with 1 snapshot - collect more, or relax MAX_CI_WIDTH_PP.')",
"    display(reliable[['n_trips', 'pct_on_time', 'ci_low', 'ci_high',",
"                     'median_delay_s', 'pct_late']].head(15))",
))

# ---------------------------------------------------------------- coverage by hour
cells.append(md(
"### Collection coverage — have I covered the service day yet?",
"",
"Distinct trips observed per **scheduled hour of day** (from the static timetable,",
"Europe/Paris service clock). This is the real 'am I done collecting?' check:",
"reliability is trustworthy only for hours with a solid bar. Empty/short bars =",
"periods not yet captured — keep the collector running to fill them.",
))
cells.append(code(
"if not events.empty:",
"    ev = events.copy()",
"    # scheduled hour from the static HH:MM:SS string (can be >=24 -> mod 24)",
"    ev['sched_hour'] = (ev['arrival_time_sched'].str.slice(0, 2)",
"                          .astype('Int64') % 24)",
"    coverage = (ev.dropna(subset=['sched_hour'])",
"                  .groupby('sched_hour')",
"                  .agg(distinct_trips=('trip_id', 'nunique'),",
"                       stop_events=('arrival_delay', 'size'))",
"                  .reindex(range(24), fill_value=0))",
"    covered = (coverage['distinct_trips'] > 0).sum()",
"    missing = [h for h in range(24) if coverage.loc[h, 'distinct_trips'] == 0]",
"    print(f'{covered}/24 hours have data | {ev[\"trip_id\"].nunique()} distinct trips so far')",
"    print('hours still empty:', missing if missing else 'none - full day covered')",
"    display(coverage.style.bar(subset=['distinct_trips'], color='#4e79a7')",
"                          .bar(subset=['stop_events'], color='#bab0ac')",
"                          .format('{:,}'))",
))

# ---------------------------------------------------------------- data dictionaries
cells.append(md(
"## 5. Data dictionaries",
"",
"The dictionaries live as standalone Markdown in the **`dictionary/`** folder so",
"they can be read outside this notebook:",
"",
"- **[`dictionary/basic.md`](dictionary/basic.md)** — base/source tables",
"  (`routes`, `stops`, `trips`, `stop_times`, `calendar_dates`,",
"  `scheduled_stop_times`, `rt`, `velo`): every column, type, PK/FK, units.",
"- **[`dictionary/analysis.md`](dictionary/analysis.md)** — derived analysis tables",
"  (`perf`, `agg`, `by_route`, `events`, `route_reliability`, `rr`, `reliable`),",
"  every metric (`n_trips`, `median/p90_delay_s`, `pct_on_time`, `ci_width_pp`, …)",
"  and the **sample-size / confidence methodology** (§4c).",
"",
"Keep them in sync with the cells above if you add columns or metrics.",
))

cells.append(md(
"## 6. Where to go next",
"- **Descriptive:** on-time performance by route/stop/hour; bottleneck stops;",
"  headway regularity; heatmaps over `stop_lat/lon`.",
"- **Predictive:** with more `rt` snapshots, frame delay/travel-time regression",
"  (features: route, stop_sequence, hour, day-of-week, upstream delay) — the",
"  LSTM / XGBoost approaches cited in the PDF.",
"- **Demand:** treat `velo` bike outflow as a mobility-demand signal to correlate",
"  with transit crowding.",
))

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

out = Path(__file__).resolve().parent.parent / "analysis.ipynb"
out.write_text(json.dumps(nb, indent=1, ensure_ascii=False))
print("wrote", out)
