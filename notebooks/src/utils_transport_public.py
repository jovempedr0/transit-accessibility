"""
Helper functions for the `1_public_transport_toulouse` notebook — they keep the
notebook lean by concentrating here the geometry (line simplification, carreau
GeoJSON) and the spatial statistics (global Moran's I / LISA). Pure functions,
with no global notebook state: everything is passed as a parameter.
"""
import numpy as np
import pandas as pd

# --- service window shared by the three notebooks ---------------------------
# Three full weeks of August 2026 (Mon 03/08 to Sun 23/08), the longest
# weekday-balanced interval that the three feeds cover at the same time: 15
# weekdays, 3 Saturdays, 3 Sundays.
#
# Why a window and not a single date, as in the first versions: the snapshot of a
# single Wednesday hides the weekend desert, which is exactly an equity dimension —
# Brno drops from 18,200 to 9,900 trips on Saturday, Toulouse goes to ~4,000 on
# Sunday. Gini, Lorenz, LISA and the MCDA classes are scale-invariant, so summing 21
# days instead of 1 does not change the method, only the composition.
#
# The limits are not an aesthetic choice: the Tisséo feed is rolling and loses
# service after 24/08 (drops to 1,156 trips/day), and it is the lowest common
# denominator among the three — Brno runs to December, Ostrava (CIS JŘ NeTEx) to
# 31/08.
SERVICE_WINDOW = (20260803, 20260823)


def window_dates(start=None, end=None):
    """
    Integer dates (YYYYMMDD) of a closed window, inclusive at both ends.

    Parameters:
        start (int | None): first date; `SERVICE_WINDOW[0]` if omitted.
        end (int | None): last date; `SERVICE_WINDOW[1]` if omitted.

    Returns:
        list[int]: dates in YYYYMMDD format, in increasing order.
    """
    a, b = (start or SERVICE_WINDOW[0]), (end or SERVICE_WINDOW[1])
    rng = pd.date_range(str(a), str(b), freq='D')
    return [int(d.strftime('%Y%m%d')) for d in rng]


_DOW = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']


def active_services(date, calendar=None, calendar_dates=None):
    """
    service_ids that actually run on a date, according to the GTFS rules.

    Handles the three forms the compared feeds take: `calendar.txt` + exceptions
    (Brno), only `calendar_dates.txt` (Tisséo publishes an empty `calendar.txt`;
    Ostrava's NeTEx conversion emits only dates), and only `calendar.txt`. A single
    date — and not "every service flagged Wednesday" — because `calendar.txt` holds
    seasonal variants that carry `wednesday == 1` and never run on the same day;
    merging everything doubles the count.

    Parameters:
        date (int): YYYYMMDD date.
        calendar (pd.DataFrame | None): `calendar.txt`, with weekday columns
            and `start_date` / `end_date`.
        calendar_dates (pd.DataFrame | None): `calendar_dates.txt`, with `date` and
            `exception_type` (1 = adds, 2 = removes).

    Returns:
        set: service_ids active on the date.
    """
    act = set()
    if calendar is not None and len(calendar):
        dow = _DOW[pd.Timestamp(str(date)).dayofweek]
        act |= set(calendar.loc[(calendar[dow] == 1)
                                & (calendar['start_date'].astype(int) <= date)
                                & (calendar['end_date'].astype(int) >= date), 'service_id'])
    if calendar_dates is not None and len(calendar_dates):
        d = calendar_dates['date'].astype(int)
        ex = calendar_dates['exception_type'].astype(int)
        act |= set(calendar_dates.loc[(d == date) & (ex == 1), 'service_id'])
        act -= set(calendar_dates.loc[(d == date) & (ex == 2), 'service_id'])
    return act


def service_days(calendar=None, calendar_dates=None, start=None, end=None):
    """
    On how many days of the window each service_id runs.

    This is the weight that turns a one-day count into a window count: a trip whose
    service runs on 15 of the 21 days counts 15 times. Resolving it this way, rather
    than sweeping the whole `stop_times` frame date by date, keeps the cost
    proportional to the number of services and not of departures.

    Parameters:
        calendar (pd.DataFrame | None): `calendar.txt`.
        calendar_dates (pd.DataFrame | None): `calendar_dates.txt`.
        start (int | None), end (int | None): window limits; `SERVICE_WINDOW`
            if omitted.

    Returns:
        pd.Series: index = service_id, value = number of active days (int).
    """
    cnt = {}
    for d in window_dates(start, end):
        for s in active_services(d, calendar, calendar_dates):
            cnt[s] = cnt.get(s, 0) + 1
    return pd.Series(cnt, dtype='int64').rename('days')


def departures_in_window(sd, days, stop_col='stop_id', service_col='service_id'):
    """
    Scheduled departures per stop over the window.

    Parameters:
        sd (pd.DataFrame): one row per (trip, stop) already carrying the trip's
            `service_id`, and already filtered by `pickup_type != 1` if the analysis
            requires it.
        days (pd.Series): output of `service_days`.
        stop_col (str), service_col (str): column names.

    Returns:
        pd.Series: index = stop_id, value = departures in the window (float).
    """
    w = sd[service_col].map(days).fillna(0).to_numpy()
    return pd.Series(w, index=sd[stop_col].to_numpy()).groupby(level=0).sum()


def window_profile(trips, days, calendar=None, calendar_dates=None,
                   start=None, end=None):
    """
    Trips per day of the window — a calendar coherence diagnostic.

    Meant to catch a broken feed before the analysis runs: if Sunday shows more
    service than a weekday, or a day comes out empty, the calendar is unusable and
    no metric derived from it means anything.

    Parameters:
        trips (pd.DataFrame): `trips.txt`, needs `service_id`.
        days (pd.Series): output of `service_days` (used only for the keys).
        calendar (pd.DataFrame | None), calendar_dates (pd.DataFrame | None): same.
        start (int | None), end (int | None): window limits.

    Returns:
        pd.DataFrame: columns `date`, `dow`, `services`, `trips`.
    """
    rows = []
    for d in window_dates(start, end):
        act = active_services(d, calendar, calendar_dates)
        rows.append({'date': d, 'dow': pd.Timestamp(str(d)).strftime('%a'),
                     'services': len(act),
                     'trips': int(trips['service_id'].isin(act).sum())})
    return pd.DataFrame(rows)


def rdp(pts, eps=1.5e-4):
    """
    Polyline simplification by Douglas–Peucker (no shapely dependency), used to
    shrink the pedestrian-network GeoJSON before displaying it on the map.

    Parameters:
        pts (list[tuple[float, float]]): (lon, lat) vertices of the line.
        eps (float): tolerance in degrees (~1.5e-4 ≈ 15 m); points that deviate
            less than `eps` from the chord are discarded.

    Returns:
        list[tuple[float, float]]: subset of the vertices that preserves the shape.
    """
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts); keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        ax, ay = pts[i]; bx, by = pts[j]; dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
        dmax, idx = 0.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            if L2 == 0:
                d = ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                d = ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5
            if d > dmax:
                dmax, idx = d, k
        if dmax > eps:
            keep[idx] = True; stack.append((i, idx)); stack.append((idx, j))
    return [pts[k] for k in range(len(pts)) if keep[k]]


def carreaux_geojson(df, lat0, half_m=100.0):
    """
    GeoJSON (FeatureCollection) with one square polygon per carreau — much lighter
    for folium than N individual rectangles.

    The half-side is converted from metres to degrees with a local equirectangular
    projection around `lat0` (longitude shrinks by cos(lat0)). The default
    `half_m=100` corresponds to the 200 m INSEE grid.

    Parameters:
        df: DataFrame with `lon` and `lat` columns at the centre of each carreau
            (traversed via `itertuples`).
        lat0 (float): reference latitude for the longitude correction.
        half_m (float): half-side of the carreau in metres (100 → 200 m cell).

    Returns:
        dict: GeoJSON FeatureCollection ready for `folium.GeoJson`.
    """
    h = half_m / 111320.0
    hl = half_m / (111320.0 * np.cos(np.radians(lat0)))
    return {'type': 'FeatureCollection', 'features': [
        {'type': 'Feature', 'properties': {},
         'geometry': {'type': 'Polygon', 'coordinates': [[
             [r.lon - hl, r.lat - h], [r.lon + hl, r.lat - h], [r.lon + hl, r.lat + h],
             [r.lon - hl, r.lat + h], [r.lon - hl, r.lat - h]]]}} for r in df.itertuples()]}


def wmedian(v, w):
    """
    Weighted median of `v` with weights `w` (e.g. value per carreau weighted by
    population). Returns the smallest value whose cumulative weight reaches half of
    the total.

    Parameters:
        v: values per unit.
        w: weight of each unit (same size as `v`).

    Returns:
        float: the weighted median.
    """
    v = np.asarray(v, float); w = np.asarray(w, float)
    o = np.argsort(v); v, w = v[o], w[o]; c = np.cumsum(w)
    return float(v[np.searchsorted(c, 0.5 * c[-1])])


def queen_neighbours(gx, gy):
    """
    *Queen* contiguity neighbourhood (up to 8 neighbours) on a regular grid, from the
    integer cell indices `(gx, gy)`.

    Parameters:
        gx, gy: integer column/row indices of each carreau on the grid.

    Returns:
        (NBc, mask, cnt):
            NBc  (int64, n×8): neighbour indices; empty slots point to 0
                 (neutralised by `mask` — never index without multiplying by mask).
            mask (float, n×8): 1.0 where there is a neighbour, 0.0 otherwise.
            cnt  (float, n):   number of neighbours of each carreau.
    """
    gx = np.asarray(gx, int); gy = np.asarray(gy, int)
    n = len(gx)
    idx = {(int(a), int(b)): i for i, (a, b) in enumerate(zip(gx, gy))}
    NB = np.full((n, 8), -1, np.int64)
    for i in range(n):
        k = 0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                j = idx.get((int(gx[i]) + dx, int(gy[i]) + dy))
                if j is not None:
                    NB[i, k] = j; k += 1
    mask = (NB >= 0).astype(float)
    cnt = mask.sum(1)
    NBc = np.where(NB >= 0, NB, 0)
    return NBc, mask, cnt


def grid_neighbours(gx, gy, rule='queen', order=1):
    """
    Generic neighbourhood on a regular grid — the parameterisable version of
    `queen_neighbours`, used in the LISA sensitivity test (the neighbour definition is
    not neutral: rook and queen give different Moran's I on the same grid).

    Parameters:
        gx, gy: integer column/row indices of each carreau on the grid.
        rule (str): 'queen' (contiguity by edge or vertex) or 'rook'
            (edge only, |dx| + |dy| <= order).
        order (int): reach in cells — 1 = 1st order, 2 = 5×5 window (queen)
            or Manhattan distance <= 2 (rook). Includes all orders up to
            `order` (cumulative neighbourhood, not a ring).

    Returns:
        (NBc, mask, cnt): same structure as `queen_neighbours`, with K columns
            instead of 8 (K = maximum number of neighbours of the chosen rule).
    """
    gx = np.asarray(gx, int); gy = np.asarray(gy, int)
    n = len(gx)
    offs = [(dx, dy)
            for dx in range(-order, order + 1)
            for dy in range(-order, order + 1)
            if (dx, dy) != (0, 0) and (rule == 'queen' or abs(dx) + abs(dy) <= order)]
    K = len(offs)
    idx = {(int(a), int(b)): i for i, (a, b) in enumerate(zip(gx, gy))}
    NB = np.full((n, K), -1, np.int64)
    for i in range(n):
        k = 0
        for dx, dy in offs:
            j = idx.get((int(gx[i]) + dx, int(gy[i]) + dy))
            if j is not None:
                NB[i, k] = j; k += 1
    mask = (NB >= 0).astype(float)
    cnt = mask.sum(1)
    NBc = np.where(NB >= 0, NB, 0)
    return NBc, mask, cnt


def bh_threshold(pval, q=0.05):
    """
    Benjamini–Hochberg (FDR) p-value threshold for the n local LISA tests — a LISA
    runs one test per carreau, and with hundreds of carreaux a bare `alpha=0.05`
    produces false positives by construction.

    Parameters:
        pval: p-values of the local tests (the `pval` output of `moran_lisa`).
        q (float): admitted false discovery rate (default 0.05).

    Returns:
        float: threshold ready to use as `alpha` in `lisa_quadrants`, which tests
            `pval < alpha` — the largest passing p-value is returned one ulp higher
            so it does not exclude itself (the pseudo p-values are discrete,
            k/(perms+1), so there are ties exactly at the threshold).
            Returns 0.0 if no test survives.
    """
    p = np.sort(np.asarray(pval, float))
    n = len(p)
    ok = p <= q * np.arange(1, n + 1) / n
    return float(np.nextafter(p[ok].max(), np.inf)) if ok.any() else 0.0


def moran_lisa(x, NBc, mask, cnt, perms=499, seed=0):
    """
    Global Moran's I and Local Moran (LISA, Anselin 1995) with row-standardised
    weights (mean of neighbours) and a pseudo p-value by conditional permutation.

    Parameters:
        x: variable per carreau (e.g. accessibility score 0–1).
        NBc, mask, cnt: neighbourhood structure from `queen_neighbours`.
        perms (int): number of permutations (default 499).
        seed (int): generator seed for reproducibility.

    Returns:
        (I_glob, z, lz, pval):
            I_glob (float): global Moran's I (= slope of the Moran scatterplot).
            z   (np.ndarray): deviation from the mean, x - mean(x).
            lz  (np.ndarray): spatial lag (mean of the neighbours' z).
            pval(np.ndarray): two-sided pseudo p-value of each carreau.
    """
    x = np.asarray(x, float)
    n = len(x)
    z = x - x.mean()
    denom = np.where(cnt > 0, cnt, 1)
    lag = lambda zv: (zv[NBc] * mask).sum(1) / denom
    lz = lag(z); m2 = (z * z).mean()
    I_glob = (z * lz).sum() / (z * z).sum()
    Ii = z * lz / m2
    rng = np.random.default_rng(seed); ge = np.zeros(n)
    for _ in range(perms):
        ge += np.abs(z * lag(z[rng.permutation(n)]) / m2) >= np.abs(Ii)
    return I_glob, z, lz, (ge + 1) / (perms + 1)


def lisa_quadrants(z, lz, pval, cnt, alpha=0.05):
    """
    LISA label of each carreau from the signs of `(z, lz)`, only where the p-value
    is significant and there are neighbours.

    Parameters:
        z, lz, pval, cnt: outputs of `moran_lisa` plus `cnt` from `queen_neighbours`.
        alpha (float): significance threshold (default 0.05).

    Returns:
        np.ndarray (dtype object): 'HH', 'LL', 'HL', 'LH' or 'ns' (not significant).
    """
    z = np.asarray(z); lz = np.asarray(lz); pval = np.asarray(pval); cnt = np.asarray(cnt)
    sig = (pval < alpha) & (cnt > 0)
    out = np.full(len(z), 'ns', dtype=object)
    out[sig & (z > 0) & (lz > 0)] = 'HH'
    out[sig & (z < 0) & (lz < 0)] = 'LL'
    out[sig & (z > 0) & (lz < 0)] = 'HL'
    out[sig & (z < 0) & (lz > 0)] = 'LH'
    return out


def cell_map(ax, lon, lat, colors, center, radius_km=None, cell_km=1.0,
             stops=None, stop_color='#5a5a5a', stop_size=1.6, cell_alpha=0.85):
    """
    Static (matplotlib) map of the cell grid, in km relative to the centre — the
    print version of the folium maps, so it can go into a report.

    Each cell becomes a square of side `cell_km`; the axes are in km with equal
    aspect, so two maps with the same `radius_km` are directly comparable (same
    physical scale).

    Parameters:
        ax: matplotlib axis to draw on.
        lon, lat: arrays with the centre of each cell (degrees).
        colors: colour of each cell (list/array of the same length).
        center (tuple): (lat0, lon0) of the clip centre.
        radius_km (float|None): if given, draws the clip circle.
        cell_km (float): cell side in km (1.0 = Eurostat grid).
        stops: DataFrame/tuple (lat, lon) of stops to mark for orientation.
        stop_color, stop_size: style of the stop points.
        cell_alpha (float): cell opacity.

    Returns:
        ax
    """
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import Rectangle, Circle

    lat0, lon0 = center
    kx = 111.320 * np.cos(np.radians(lat0))          # km per degree of longitude
    x = (np.asarray(lon) - lon0) * kx
    y = (np.asarray(lat) - lat0) * 111.320
    h = cell_km / 2

    pc = PatchCollection([Rectangle((xi - h, yi - h), cell_km, cell_km) for xi, yi in zip(x, y)],
                         facecolors=list(colors), edgecolors='none', alpha=cell_alpha, zorder=2)
    ax.add_collection(pc)

    if stops is not None:
        slat, slon = stops
        ax.scatter((np.asarray(slon) - lon0) * kx, (np.asarray(slat) - lat0) * 111.320,
                   s=stop_size, c=stop_color, lw=0, alpha=0.85, zorder=3)

    if radius_km is not None:
        ax.add_patch(Circle((0, 0), radius_km, fill=False, ec='#333', lw=1.2, zorder=4))
        lim = radius_km * 1.06
        ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
    else:
        ax.autoscale_view()
    ax.set_aspect('equal')
    return ax
