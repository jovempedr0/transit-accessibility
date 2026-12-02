import io
import re
import json
import glob
import math
import time
import zipfile

import requests
import py7zr
import numpy as np
import pandas as pd
import networkx as nx
import matplotlib.pyplot as plt

from pathlib import Path


def _find_root(start: Path) -> Path:
    """
    Walk up the directory tree from `start` until the project root is found
    (the folder containing `data/processed`), so the notebook works regardless of
    the cwd (notebooks/, scripts/ or the root).

    Parameters:
        start (Path): Starting directory (typically Path.cwd()).

    Returns:
        Path: The project root, or `start` if nothing is found.
    """
    for p in [start, *start.parents]:
        if (p / 'data' / 'processed').exists():
            return p
    return start


def load_velo(VELO: Path) -> pd.DataFrame:
    """
    Load all available VeloToulouse station snapshots and merge with the latest station info.

    Returns a DataFrame with the following columns:
		- station_id: Unique identifier for the station
		- num_bikes_available: Number of bikes currently available at the station
		- vehicle_types_available: List of vehicle types available at the station
		- num_bikes_disabled: Number of bikes currently disabled at the station
		- num_docks_available: Number of docks currently available at the station
		- num_docks_disabled: Number of docks currently disabled at the station
		- is_installed: Whether the station is installed (1) or not (0)
		- is_renting: Whether the station is renting bikes (1) or not (0)
		- is_returning: Whether the station is accepting returns (1) or not (0)
		- last_reported: Timestamp of the last report from the station
		- snapshot: Timestamp of the snapshot
		- name: Name of the station
		- lat: Latitude of the station
		- lon: Longitude of the station
		- capacity: Total capacity of the station (number of docks)
		- occupancy: Ratio of available bikes to total capacity (num_bikes_available / capacity)
    """
    info_files = sorted(glob.glob(str(VELO / 'station_information_*.json')))
    if not info_files:
        return pd.DataFrame()
    info = pd.json_normalize(json.load(open(info_files[-1]))['data']['stations'])
    info = info[['station_id', 'name', 'lat', 'lon', 'capacity']]

    # new format: tidy snapshots in Parquet (collect_velo.py)
    status_parquets = sorted(glob.glob(str(VELO / 'status_*.parquet')))
    if status_parquets:
        status = pd.concat((pd.read_parquet(f) for f in status_parquets), ignore_index=True)
        return status.merge(info, on='station_id', how='left')

    # fallback: legacy snapshots in JSON (download_static.py)
    status_files = sorted(glob.glob(str(VELO / 'station_status_*.json')))
    if not status_files:
        return pd.DataFrame()
    frames = []
    for f in status_files:
        d = json.load(open(f))
        s = pd.json_normalize(d['data']['stations'])
        s['snapshot'] = pd.to_datetime(d['last_updated'], unit='s', utc=True)
        frames.append(s)
    status = pd.concat(frames, ignore_index=True)
    return status.merge(info, on='station_id', how='left')


def _overpass(query, dst, timeout=180, UA=None, OVERPASS=None):
    """
    POST an Overpass query; save the JSON to dst (uses the cache if it exists).

    Parameters:
		query (str): The Overpass query to be executed.
		dst (Path): The destination path to save the JSON response.
		timeout (int): The timeout for the request in seconds.
		UA (dict): The user agent headers for the request.
		OVERPASS (str): The Overpass API endpoint.

	Returns:
		dict: The JSON response from the Overpass API.

	Raises:
		RuntimeError: If the Overpass API fails to return a valid response after multiple attempts.
    """
    if dst.exists() and dst.stat().st_size > 50:
        return json.load(open(dst))
    for attempt in range(4):
        try:
            r = requests.post(OVERPASS, data={'data': query}, headers=UA, timeout=timeout)
            if r.status_code == 200 and r.text.startswith('{'):
                d = r.json(); json.dump(d, open(dst, 'w')); time.sleep(1); return d
        except Exception:
            pass
        time.sleep(6)
    raise RuntimeError(f'Overpass failed for {dst.name}')


def _hav(la1, lo1, la2, lo2):
    """
    Compute the distance between two points on the Earth's surface using the Haversine formula.

    Parameters:
		la1 (float): Latitude of the first point in degrees.
		lo1 (float): Longitude of the first point in degrees.
		la2 (float): Latitude of the second point in degrees.
		lo2 (float): Longitude of the second point in degrees.

  	Returns:
		float: Distance between the two points in metres.
    """
    p = math.pi/180
    a = 0.5-math.cos((la2-la1)*p)/2+math.cos(la1*p)*math.cos(la2*p)*(1-math.cos((lo2-lo1)*p))/2
    return 12742000*math.asin(math.sqrt(a))


def _knn(xq, yq, node_x, node_y, k=6, chunk=40):
    """
    Generate the k nearest neighbours for each query point (xq, yq) from a set of nodes (node_x, node_y).

    Parameters:
        xq (np.ndarray): Array of x coordinates of the query points.
        yq (np.ndarray): Array of y coordinates of the query points.
        node_x (np.ndarray): Array of x coordinates of the graph nodes.
        node_y (np.ndarray): Array of y coordinates of the graph nodes.
        k (int): Number of nearest neighbours to return.
        chunk (int): Chunk size for batch processing.

    Returns:
        I (np.ndarray): Indices of the k nearest neighbours for each query point.
        D (np.ndarray): Distances to the k nearest neighbours for each query point
    """
    I = np.empty((len(xq), k), dtype=np.int64); D = np.empty((len(xq), k))
    for i in range(0, len(xq), chunk):
        dx = xq[i:i+chunk, None].astype(np.float32) - node_x[None]
        dy = yq[i:i+chunk, None].astype(np.float32) - node_y[None]
        d2 = dx*dx + dy*dy
        a = np.argpartition(d2, k, axis=1)[:, :k]
        dd = np.take_along_axis(d2, a, axis=1)
        o = np.argsort(dd, axis=1)
        I[i:i+chunk] = np.take_along_axis(a, o, axis=1)
        D[i:i+chunk] = np.sqrt(np.take_along_axis(dd, o, axis=1))
    return I, D


def net_dist_to_stations(qx, qy, sx, sy, node_x, node_y, node_ids, G, snap_r=45.0, kq=6) -> np.ndarray:
    """
    Walking distance from each point (qx,qy) to the nearest VélôToulouse station,
    via multi-source Dijkstra on the pedestrian graph (crosses the Garonne only at bridges).

    Robust snapping (avoids the artefact 'snapped to the node on the wrong side of the street/barrier'):
      - each station connects to ALL nodes within <= snap_r m (not just the nearest);
      - each query point uses the minimum over its kq nearest nodes.

    Parameters:
        qx (np.ndarray): Array of x coordinates of the query points.
        qy (np.ndarray): Array of y coordinates of the query points.
        sx (np.ndarray): Array of x coordinates of the stations.
        sy (np.ndarray): Array of y coordinates of the stations.
        node_x (np.ndarray): Array of x coordinates of the graph nodes.
        node_y (np.ndarray): Array of y coordinates of the graph nodes.
        node_ids (np.ndarray): Graph node ids (same order as node_x/node_y).
        G (nx.Graph): Pedestrian graph (edges weighted by distance in metres).
        snap_r (float): Snapping radius in metres for connecting stations to graph nodes.
        kq (int): Number of nearest neighbours to consider for each query point.

    Returns:
        np.ndarray: Array of walking distances from each query point to the nearest station.
    """
    sI, sD = _knn(sx, sy, node_x, node_y, k=8)
    best = {}
    for r in range(len(sx)):
        within = [(int(node_ids[sI[r, j]]), float(sD[r, j])) for j in range(sI.shape[1]) if sD[r, j] <= snap_r]
        if not within:
            within = [(int(node_ids[sI[r, 0]]), float(sD[r, 0]))]
        for nid, o in within:
            if nid not in best or o < best[nid]: best[nid] = o
    G.add_node('__SRC__')
    for nid, o in best.items(): G.add_edge('__SRC__', nid, weight=o)
    dsrc = nx.single_source_dijkstra_path_length(G, '__SRC__'); G.remove_node('__SRC__')
    qI, qD = _knn(qx, qy, node_x, node_y, k=kq)
    netd = np.full(len(qx), np.inf)
    for j in range(kq):
        cand = np.array([dsrc.get(int(node_ids[qI[r, j]]), np.inf) for r in range(len(qx))]) + qD[:, j]
        netd = np.minimum(netd, cand)
    return netd


# --- EPSG:3035 (ETRS89-LAEA, GRS80) inverso ---------------------------------
# the INSEE carreau id carries N,E in 3035
_a = 6378137.0; _f = 1/298.257222101; _e2 = 2*_f-_f*_f; _e = np.sqrt(_e2)
_lat0 = np.radians(52.0); _lon0 = np.radians(10.0); _FE = 4321000.0; _FN = 3210000.0


def _q(phi):
    """
    Auxiliary function for the inverse Lambert Azimuthal Equal Area projection.

    Parameters:
		phi (float): Latitude in radians.

    Returns:
		float: The computed value based on the input latitude.
    """
    s = np.sin(phi); return (1-_e2)*(s/(1-_e2*s*s)-(1/(2*_e))*np.log((1-_e*s)/(1+_e*s)))


_qP = _q(np.pi/2); _b0 = np.arcsin(_q(_lat0)/_qP); _Rq = _a*np.sqrt(_qP/2)
_D = (_a*np.cos(_lat0)/np.sqrt(1-_e2*np.sin(_lat0)**2))/(_Rq*np.cos(_b0))


def laea_inv(E, Nn):
    """
    Lambert Azimuthal Equal Area inverse projection from EPSG:3035 to geographic coordinates (latitude, longitude).

    Parameters:
		E (float or np.ndarray): Easting coordinate(s) in meters.
		Nn (float or np.ndarray): Northing coordinate(s) in meters.
    """
    x = E-_FE; y = Nn-_FN; rho = np.sqrt((x/_D)**2+(_D*y)**2); rho = np.where(rho == 0, 1e-12, rho)
    C = 2*np.arcsin(rho/(2*_Rq))
    beta = np.arcsin(np.cos(C)*np.sin(_b0)+(_D*y*np.sin(C)*np.cos(_b0))/rho)
    lon = _lon0+np.arctan2(x*np.sin(C), _D*rho*np.cos(_b0)*np.cos(C)-_D*_D*y*np.sin(_b0)*np.sin(C))
    lat = (beta+(_e2/3+31*_e2**2/180+517*_e2**3/5040)*np.sin(2*beta)
               +(23*_e2**2/360+251*_e2**3/3780)*np.sin(4*beta)
               +(761*_e2**3/45360)*np.sin(6*beta))
    return np.degrees(lat), np.degrees(lon)


def build_pop_parquet(INSEE: Path, POP_PARQUET: Path, cov: pd.DataFrame, UA: dict) -> pd.DataFrame:
    """
    Extract Filosofi 2019 population data from INSEE, convert to lat/lon, and save as Parquet.

    Parameters:
        INSEE (Path): Directory with the INSEE data (where the csv/zip is looked up/downloaded).
        POP_PARQUET (Path): Output path of the consolidated parquet.
        cov (pd.DataFrame): Stations DataFrame (used to define the clipping bounding box).
        UA (dict): User-Agent headers for the download.

    Returns:
        pd.DataFrame: The population data with geographic coordinates.
    """
    csv = INSEE / 'carreaux_200m_met.csv'
    if not csv.exists():
        zp = INSEE / 'Filosofi2019_carreaux_200m_csv.zip'
        if not zp.exists():
            url = 'https://www.insee.fr/fr/statistiques/fichier/7655475/Filosofi2019_carreaux_200m_csv.zip'
            r = requests.get(url, headers=UA, timeout=300, stream=True)
            with open(zp, 'wb') as fo:
                for ch in r.iter_content(1 << 20): fo.write(ch)
        inner = zipfile.ZipFile(zp).read('Filosofi2019_carreaux_200m_csv.7z')
        py7zr.SevenZipFile(io.BytesIO(inner)).extractall(path=INSEE)
    mg2 = 0.02
    Sb, Wb, Nb, Eb = cov.lat.min()-mg2, cov.lon.min()-mg2, cov.lat.max()+mg2, cov.lon.max()+mg2
    rx = re.compile(r'N(\d+)E(\d+)'); parts = []
    for chunk in pd.read_csv(csv, sep=',', usecols=['idcar_200m', 'ind'], dtype=str, chunksize=300000):
        m = chunk['idcar_200m'].str.extract(rx)
        la, lo = laea_inv(m[1].astype(float).to_numpy()+100, m[0].astype(float).to_numpy()+100)
        k = (la >= Sb)&(la <= Nb)&(lo >= Wb)&(lo <= Eb)
        if k.any():
            parts.append(pd.DataFrame({'lat': la[k], 'lon': lo[k], 'ind': chunk['ind'].astype(float).to_numpy()[k]}))
    out = pd.concat(parts, ignore_index=True); out.to_parquet(POP_PARQUET); return out


def _vehicle_split(cell):
    """
    Extract the bike count per type from the GBFS field
    `vehicle_types_available` (list of dicts {vehicle_type_id, count}).

    Parameters:
        cell: value of the vehicle_types_available cell (list | None).

    Returns:
        pd.Series: {'n_mech': int, 'n_elec': int}.
    """
    out = {'n_mech': 0, 'n_elec': 0}
    for it in (cell or []):
        vt = it.get('vehicle_type_id')
        if vt == 'mechanical':
            out['n_mech'] = it.get('count', 0)
        elif vt == 'electrical':
            out['n_elec'] = it.get('count', 0)
    return pd.Series(out)


def station_state(velo: pd.DataFrame, snapshot=None) -> pd.DataFrame:
    """
    Per-station state from a snapshot of the VeloToulouse dataframe.
    Basis for the other analyses: occupancy, electric/mechanical split,
    availability (empty/full) and breakdown indicators.

    Parameters:
        velo (pd.DataFrame): output of load_velo (may contain several snapshots).
        snapshot: instant to use; None = the most recent.

    Returns:
        pd.DataFrame: one row per station, with columns:
            occupancy   - fill level (num_bikes_available / capacity), 0..1
            n_mech      - mechanical bikes available
            n_elec      - electric bikes available
            pct_elec    - share of electric among the available bikes
            dry         - True if 0 bikes available (nothing to pick up)
            full        - True if 0 docks available (nowhere to return)
            no_elec     - True if 0 electric bikes available
            ghost_slots - capacity slots not accounted for (anomaly)
            broken_units- num_bikes_disabled + num_docks_disabled + ghost_slots
            broken_rate - broken_units / capacity
            offline     - True if the station reports nothing (probably down,
                          distinct from physically broken bikes)
            out_of_service - installed but not renting or not accepting returns
    """
    v = velo.copy()
    if snapshot is None:
        snapshot = v['snapshot'].max()
    v = v[v['snapshot'] == snapshot].copy()
    v = v[v['name'].fillna('').str.strip() != '']          # drop stations without a name

    # fill level
    v['occupancy'] = (v.num_bikes_available / v.capacity.replace(0, np.nan)).clip(0, 1)

    # electric / mechanical split — robust to execution order:
    # uses vehicle_types_available if present; otherwise falls back to the already
    # extracted columns (num_bikes_*_available); otherwise marks as unavailable (NaN).
    if 'vehicle_types_available' in v.columns:
        v = pd.concat([v, v['vehicle_types_available'].apply(_vehicle_split)], axis=1)
    elif {'num_bikes_mechanical_available', 'num_bikes_electrical_available'} <= set(v.columns):
        v['n_mech'] = v['num_bikes_mechanical_available']
        v['n_elec'] = v['num_bikes_electrical_available']
    else:
        v['n_mech'] = np.nan; v['n_elec'] = np.nan
    v['pct_elec'] = v.n_elec / v.num_bikes_available.replace(0, np.nan)

    # availability (two sides of the service)
    v['dry'] = v.num_bikes_available == 0                   # no bikes to pick up
    v['full'] = v.num_docks_available == 0                  # no docks to return to
    v['no_elec'] = v.n_elec == 0                            # no electric bike available

    # breakdown: out-of-service bikes/docks + capacity slots not accounted for
    accounted = (v.num_bikes_available + v.num_bikes_disabled
                 + v.num_docks_available + v.num_docks_disabled)
    v['ghost_slots'] = (v.capacity - accounted).clip(lower=0)

    # offline: station reports NOTHING (0 bikes/docks/disabled) -> probably
    # dismantled/down, not physically broken bikes. Distinct from broken_rate:
    # here the whole capacity becomes ghost for lack of data.
    v['offline'] = accounted == 0

    v['broken_units'] = v.num_bikes_disabled + v.num_docks_disabled + v.ghost_slots
    v['broken_rate'] = v.broken_units / v.capacity.replace(0, np.nan)
    v['out_of_service'] = (v.is_installed == 1) & ((v.is_renting == 0) | (v.is_returning == 0))

    cols = ['station_id', 'name', 'lat', 'lon', 'capacity',
            'num_bikes_available', 'num_docks_available', 'occupancy',
            'n_mech', 'n_elec', 'pct_elec',
            'dry', 'full', 'no_elec',
            'num_bikes_disabled', 'num_docks_disabled', 'ghost_slots',
            'broken_units', 'broken_rate', 'offline', 'out_of_service']
    cols = [c for c in cols if c in v.columns]     # tolerates missing columns (e.g. dropped station_id)
    return v[cols].reset_index(drop=True)


# ===========================================================================
# Access equity — Gini / Lorenz of accessible capacity per inhabitant
# ===========================================================================

def gini(values, weights=None) -> float:
    """
    Gini coefficient of `values`, optionally weighted by `weights`
    (e.g. population of each carreau). 0 = perfect equality, 1 = maximum
    inequality. Weighted = Gini of the distribution of the resource among inhabitants.

    Parameters:
        values: resource per unit (e.g. accessible capacity per carreau).
        weights: weight of each unit (e.g. number of inhabitants). None = uniform.

    Returns:
        float: Gini coefficient (np.nan if there is no valid data).
    """
    v = np.asarray(values, dtype=float)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    m = np.isfinite(v) & np.isfinite(w) & (w > 0)
    v, w = v[m], w[m]
    if v.size == 0 or (v * w).sum() == 0:
        return np.nan
    order = np.argsort(v)
    v, w = v[order], w[order]
    cw = np.concatenate([[0.0], np.cumsum(w)]); cw /= cw[-1]        # pop. share
    cvw = np.concatenate([[0.0], np.cumsum(v * w)]); cvw /= cvw[-1]  # resource share
    area = np.sum((cw[1:] - cw[:-1]) * (cvw[1:] + cvw[:-1]) / 2.0)  # area under Lorenz
    return 1.0 - 2.0 * area


def lorenz_points(values, weights=None):
    """
    Points of the Lorenz curve (starting at (0,0)): cumulative share of
    population vs cumulative share of the resource, ordered from least to most served.

    Returns:
        (pop_share, resource_share): two np.ndarray to plot. The diagonal
        pop_share==resource_share is perfect equality.
    """
    v = np.asarray(values, dtype=float)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    m = np.isfinite(v) & np.isfinite(w) & (w > 0)
    v, w = v[m], w[m]
    order = np.argsort(v)
    v, w = v[order], w[order]
    cw = np.concatenate([[0.0], np.cumsum(w)]); cw /= cw[-1]
    cvw = np.concatenate([[0.0], np.cumsum(v * w)])
    tot = cvw[-1]
    cvw = cvw / tot if tot > 0 else cvw
    return cw, cvw


def plot_lorenz(pop_share, resource_share, gini_value, ax=None,
                title="Lorenz curve — equity of access to VéloToulouse",
                source="INSEE Filosofi 2019 · capacity accessible on foot (400 m radius)",
                recurso="accessible capacity"):
    """
    Draw a publication-ready Lorenz curve (static figure for the report).
    Validated accessible palette (dataviz): blue series `#2a78d6`, text in ink
    tokens, equality line in grey — single series, no legend box (direct labels).

    Parameters:
        pop_share, resource_share: output of lorenz_points (cumulative shares 0..1).
        gini_value: Gini coefficient to annotate.
        ax: matplotlib axis; None creates a new square figure.
        title, source: title and source note.
        recurso: name of the resource, for the Y axis label.

    Returns:
        (fig, ax) from matplotlib.
    """
    # dataviz palette tokens (light mode)
    BLUE = "#2a78d6"; INK = "#0b0b0b"; INK2 = "#52514e"
    MUTED = "#898781"; GRID = "#e1e0d9"; AXIS = "#c3c2b7"; SURF = "#fcfcfb"

    x = np.asarray(pop_share, float); y = np.asarray(resource_share, float)
    if ax is None:
        fig, ax = plt.subplots(figsize=(5.2, 5.2))
    else:
        fig = ax.figure
    fig.set_facecolor(SURF); ax.set_facecolor(SURF)

    # perfect-equality line (reference) + Lorenz curve (series)
    ax.plot([0, 1], [0, 1], ls="--", lw=1.4, color=MUTED, zorder=2)
    ax.fill_between(x, y, x, color=BLUE, alpha=0.14, lw=0, zorder=1)  # inequality area
    ax.plot(x, y, color=BLUE, lw=2.0, solid_capstyle="round", zorder=3)

    # point for the 50% least served
    y50 = float(np.interp(0.5, x, y))
    ax.vlines(0.5, y50, 0.5, color=MUTED, lw=1.0, ls=":", zorder=2)
    ax.plot(0.5, y50, "o", ms=5, color=BLUE, zorder=4)
    ax.annotate(f"least-served 50%\nhold {y50*100:.0f}% of the resource",
                xy=(0.5, y50), xytext=(0.55, 0.17),
                va="bottom", ha="left", fontsize=8.5, color=INK2,
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))

    # direct labels (no legend box — single series)
    ax.text(0.72, 0.74, "perfect equality", rotation=45, rotation_mode="anchor",
            va="bottom", ha="center", fontsize=8.5, color=MUTED)
    ax.text(0.82, max(np.interp(0.82, x, y) - 0.05, 0.05), "VéloToulouse",
            va="top", ha="center", fontsize=9, color=BLUE, fontweight="bold")

    # Gini annotation (in ink, not in the series colour)
    ax.text(0.045, 0.90, f"Gini = {gini_value:.2f}", fontsize=13, color=INK,
            fontweight="bold")

    # eixos / chrome recessivo
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.set_aspect("equal")
    ax.set_xlabel("cumulative share of the population", fontsize=9.5, color=INK2)
    ax.set_ylabel(f"cumulative share of the {recurso}", fontsize=9.5, color=INK2)
    ax.set_title(title, fontsize=11, color=INK, pad=10, loc="left")
    ax.grid(True, color=GRID, lw=0.6, zorder=0)
    ax.tick_params(colors=MUTED, labelsize=8.5, length=0)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(AXIS)
    ax.text(0, -0.13, source, transform=ax.transAxes, fontsize=7.5, color=MUTED)
    fig.tight_layout()
    return fig, ax


def accessible_capacity(qx, qy, sx, sy, capacity, radius) -> np.ndarray:
    """
    Total station capacity within <= `radius` metres of each query point,
    by Euclidean distance in projected coordinates (metres). Supply proxy
    for the equity analysis.

    Note: uses straight-line distance (fast and vectorisable). The binary
    served/not-served coverage still uses network distance
    (`net_dist_to_stations`); here straight-line is acceptable as a supply measure.

    Parameters:
        qx, qy: projected coords (m) of the query points (e.g. carreaux).
        sx, sy: projected coords (m) of the stations.
        capacity: capacity of each station (same order as sx/sy).
        radius: radius in metres.

    Returns:
        np.ndarray: accessible capacity per query point.
    """
    qx = np.asarray(qx, float); qy = np.asarray(qy, float)
    sx = np.asarray(sx, float); sy = np.asarray(sy, float)
    cap = np.asarray(capacity, float)
    r2 = float(radius) ** 2
    out = np.empty(len(qx))
    for i in range(0, len(qx), 512):                # chunk to bound memory
        dx = qx[i:i+512, None] - sx[None]
        dy = qy[i:i+512, None] - sy[None]
        within = (dx * dx + dy * dy) <= r2
        out[i:i+512] = (within * cap[None]).sum(axis=1)
    return out


def net_accessible_capacity(qx, qy, sx, sy, capacities, node_x, node_y,
                            node_ids, G, radius, snap_r=45.0):
    """
    Capacity of stations accessible from each point (qx,qy) within `radius`
    metres **along the pedestrian network** (not straight-line) — network version of
    `accessible_capacity`, consistent with `net_dist_to_stations`.

    For each station: connects to the nodes within <= snap_r and runs a Dijkstra
    limited to `radius`; adds the station's capacity to every reached node. Each
    query point gets the value of its nearest node (the point→node snap, tens of
    metres, is neglected — same approximation used on the station side).

    Parameters:
        qx, qy: projected coords (m) of the query points.
        sx, sy: projected coords (m) of the stations.
        capacities: array (n_stations,) OR list of arrays — allows computing
            several capacities (e.g. total and usable) in a single pass.
        node_x, node_y, node_ids: graph nodes (projected coords + ids).
        G: pedestrian graph (nx.Graph, edges weighted in metres).
        radius: network radius in metres.
        snap_r: station→node snapping radius in metres.

    Returns:
        np.ndarray if `capacities` is 1D; otherwise a list of np.ndarray, in the
        same order as the capacities provided.
    """
    single = np.ndim(capacities) == 1
    caps = [np.asarray(capacities, float)] if single else [np.asarray(c, float) for c in capacities]
    id_to_idx = {int(nid): i for i, nid in enumerate(node_ids)}
    node_caps = [np.zeros(len(node_ids)) for _ in caps]

    sI, sD = _knn(sx, sy, node_x, node_y, k=8)
    for r in range(len(sx)):
        within = [(int(node_ids[sI[r, j]]), float(sD[r, j]))
                  for j in range(sI.shape[1]) if sD[r, j] <= snap_r]
        if not within:
            within = [(int(node_ids[sI[r, 0]]), float(sD[r, 0]))]
        G.add_node('__SRC__')
        for nid, off in within:
            G.add_edge('__SRC__', nid, weight=off)
        reached = nx.single_source_dijkstra_path_length(G, '__SRC__', cutoff=radius)
        G.remove_node('__SRC__')
        for nid in reached:
            idx = id_to_idx.get(int(nid)) if nid != '__SRC__' else None
            if idx is not None:
                for k in range(len(caps)):
                    node_caps[k][idx] += caps[k][r]

    qI, _ = _knn(qx, qy, node_x, node_y, k=1)
    res = [nc[qI[:, 0]] for nc in node_caps]
    return res[0] if single else res


# ===========================================================================
# Multi-criteria analysis — accessibility score and classes (A/B/C/D)
# ===========================================================================

def accessibility_score(criteria: dict, weights: dict = None) -> np.ndarray:
    """
    Accessibility score = weighted mean of criteria already normalised to 0..1.

    Parameters:
        criteria: {name: array 0..1} — e.g. proximity, capacity, reliability.
        weights: {name: weight} for each criterion; None = equal weights.

    Returns:
        np.ndarray: composite score per unit (0..1, higher = more accessible).
    """
    names = list(criteria)
    M = np.vstack([np.clip(np.asarray(criteria[n], float), 0, 1) for n in names])
    w = np.ones(len(names)) if weights is None else np.array([weights[n] for n in names], float)
    w = w / w.sum()
    return (M * w[:, None]).sum(axis=0)


def ahp_weights(matrix):
    """
    AHP weights (Analytic Hierarchy Process, Saaty) from a reciprocal pairwise
    comparison matrix of the criteria.

    Parameters:
        matrix: n×n array; a_ij = importance of criterion i over j (Saaty
            scale 1..9), with a_ji = 1/a_ij on the reciprocal diagonal.

    Returns:
        (weights, CR): normalised weights (principal eigenvector) and the
        **consistency ratio** CR. CR < 0.10 indicates consistent judgements.
    """
    A = np.asarray(matrix, float)
    n = A.shape[0]
    vals, vecs = np.linalg.eig(A)
    k = int(np.argmax(vals.real))
    w = np.abs(vecs[:, k].real); w = w / w.sum()
    lam = float(vals[k].real)
    CI = (lam - n) / (n - 1) if n > 1 else 0.0
    RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12,
          6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45}.get(n, 1.49)   # Saaty random indices
    CR = CI / RI if RI > 0 else 0.0
    return w, CR


def classify_accessibility(score, has_access, pop_weights,
                           levels=("A", "B", "C"), noaccess_label="D"):
    """
    Accessibility class per unit (carreau), from the composite score.

    - `has_access` False (no station in range) -> `noaccess_label` (e.g. 'D').
    - Among units WITH access: **population-weighted terciles of the score**
      -> levels[0] (best) .. levels[-1] (worst). Tied scores fall in the same
      class (cut by value, not by rank).

    Parameters:
        score: composite score (output of accessibility_score).
        has_access: bool per unit (e.g. acc_capacity > 0).
        pop_weights: population of each unit (weights the cuts).
        levels: labels of the classes with access, best to worst.
        noaccess_label: label for the units without access.

    Returns:
        np.ndarray (dtype object): class per unit.
    """
    score = np.asarray(score, float)
    m = np.asarray(has_access, bool)
    w = np.asarray(pop_weights, float)
    cls = np.array([noaccess_label] * len(score), dtype=object)
    if m.sum() == 0:
        return cls
    s = score[m]; ws = w[m]
    order = np.argsort(s)
    cw = (np.cumsum(ws[order]) - 0.5 * ws[order]) / ws.sum()          # cumulative pop. position
    q = np.interp(np.linspace(0, 1, len(levels) + 1)[1:-1], cw, s[order])  # tercile cuts
    bins = np.digitize(s, q)                                          # 0 (worst) .. k-1 (best)
    label_by_bin = list(reversed(levels))                            # bin 0 -> worst level
    cls[np.where(m)[0]] = [label_by_bin[b] for b in bins]
    return cls


# ===========================================================================
# Occupancy profiles and station classification (O'Brien et al. 2014)
# ===========================================================================

def occupancy_profiles(velo: pd.DataFrame, freq: str = "60min",
                       tz: str = "Europe/Paris") -> pd.DataFrame:
    """
    Daily occupancy profile per station: mean occupancy per time-of-day slot,
    aggregated over all collected days. Basis of the O'Brien et al. (2014)
    classification — needs MANY snapshots across days to be meaningful.

    Parameters:
        velo: output of load_velo (ideally with many snapshots).
        freq: size of the time slot (e.g. '30min', '60min').
        tz: time zone used to define the local hour of day.

    Returns:
        pd.DataFrame: index=station_id, columns='HH:MM' slots, values=mean
        occupancy (0..1). With few snapshots it returns few columns (warning printed).
    """
    v = velo.copy()
    if "occupancy" not in v.columns:
        v["occupancy"] = (v.num_bikes_available / v.capacity.replace(0, np.nan)).clip(0, 1)
    ts = pd.to_datetime(v["snapshot"], utc=True).dt.tz_convert(tz)
    v = v.assign(tod=ts.dt.floor(freq).dt.strftime("%H:%M"))

    n_days = ts.dt.date.nunique()
    prof = v.pivot_table(index="station_id", columns="tod",
                         values="occupancy", aggfunc="mean")
    if prof.shape[1] < 6 or n_days < 3:
        print(f"[occupancy_profiles] WARNING: only {prof.shape[1]} time slots in "
              f"{n_days} day(s) — clustering is not meaningful yet. "
              f"Let the collector run for more days.")
    return prof


def _kmeans(X: np.ndarray, k: int, n_init: int = 10, max_iter: int = 100, seed: int = 0) -> tuple:
    """
    Simple (vectorised) k-means for occupancy profiles. Returns labels and centroids.
    
    Parameters:
        X (np.ndarray): 2D array of profiles (n_samples x n_features).
        k (int): number of clusters.
        n_init (int): number of random initialisations.
        max_iter (int): maximum number of iterations per initialisation.
        seed (int): seed for the random number generator.
        
    Returns:
        (labels, centroids): cluster labels and corresponding centroids.
    """
    rng = np.random.default_rng(seed)
    n = len(X)
    k = min(k, n)
    best_labels, best_C, best_inertia = None, None, np.inf
    for _ in range(n_init):
        C = X[rng.choice(n, k, replace=False)].copy()
        labels = np.zeros(n, dtype=int)
        for _ in range(max_iter):
            d = ((X[:, None, :] - C[None]) ** 2).sum(-1)
            new_labels = d.argmin(1)
            C = np.array([X[new_labels == j].mean(0) if np.any(new_labels == j) else C[j]
                          for j in range(k)])
            if np.array_equal(new_labels, labels):
                labels = new_labels
                break
            labels = new_labels
        d = ((X[:, None, :] - C[None]) ** 2).sum(-1)
        inertia = d[np.arange(n), labels].sum()
        if inertia < best_inertia:
            best_inertia, best_labels, best_C = inertia, labels, C
    return best_labels, best_C


def cluster_profiles(profiles: pd.DataFrame, k: int = 4, normalize: bool = True,
                     seed: int = 0) -> pd.Series:
    """
    Group stations by their daily occupancy profiles into k types (O'Brien et al.
    2014). With normalize=True it groups by the SHAPE of the profile (z-score per
    station), separating residential/employment/leisure patterns independent of the
    mean level.

    Parameters:
        profiles: output of occupancy_profiles (station_id x time slots).
        k: number of groups.
        normalize: z-score per station before grouping (recommended).
        seed: k-means seed.

    Returns:
        pd.Series: cluster label (int) per station_id.
    """
    prof = profiles.dropna(axis=0, how="any")            # only stations with a complete profile
    if len(prof) < k:
        raise ValueError(f"only {len(prof)} stations with a complete profile; "
                         f"need >= k={k}. Collect more snapshots first.")
    X = prof.to_numpy(dtype=float)
    if normalize:
        mu = X.mean(1, keepdims=True); sd = X.std(1, keepdims=True)
        sd[sd == 0] = 1.0
        X = (X - mu) / sd
    labels, _ = _kmeans(X, k, seed=seed)
    return pd.Series(labels, index=prof.index, name="cluster")
