"""Zone system — aggregation of population cells into traffic zones.

Cell-to-cell OD would be 25,320² ≈ 641 million pairs in Toulouse, which rules out
both path precomputation and the ~20 thousand evaluations of the search. We
aggregate into a few hundred zones, with variable resolution: fine where the
network is dense and load concentrates, coarse in the periphery, which basically
only generates trips.

For Toulouse, each zone also gets its EMC² 2023 concentric ring, because the
published modal shares and OD marginals are *per ring* — this is what anchors the
model in measured rather than assumed data. Since we do not have the commune
boundaries, the ring boundaries are calibrated by population: we choose the radii
that reproduce the totals the survey publishes.

Pure functions over arrays; reading and writing live in the entry point.
"""
import numpy as np
import pandas as pd

# --- Toulouse ---------------------------------------------------------------
TOULOUSE_CENTRE = (43.6045, 1.4440)     # Capitole
TOULOUSE_R_MAX_KM = 30.0                # beyond this there is no Tisséo stop

# Population per ring, EMC² 2023. Source: docs/demand_anchors.md
EMC2_RING_POP = {
    "Toulouse": 507_000,
    "1e couronne": 479_000,
    "2e couronne": 200_000,
    "3e couronne": 215_000,
}

# Zoning resolution: (maximum radius in km, zone side in 1 km cells).
# Fine core out to 8 km — covers practically the whole heavy network and the
# dense population — stepping down gently to the edge. Chosen by comparison, not
# by intuition: see scripts/study_zone_resolution.py. At the same cost as the
# initial zoning ((5,1),(15,2),(30,4)) it reduces the access error by 16%, the
# p95 tail by 21% and the ring drift by 56%.
DEFAULT_RESOLUTION = ((8.0, 1), (16.0, 2), (24.0, 3), (30.0, 4))

# Zones below this are merged into the nearest neighbour in the same ring.
# Knee of the cost x distortion curve: above 400 the marginal efficiency halves.
# See scripts/study_zone_threshold.py.
DEFAULT_MERGE_MIN_POP = 400


def local_xy(lat, lon, centre):
    """Local flat projection in km (equirectangular), sufficient at the 30 km scale.

    Avoids depending on a CRS library for a small area where the distortion is
    negligible: at ~30 km from the centre the error stays below 0.1%.
    """
    lat0, lon0 = centre
    kx = 111.32 * np.cos(np.radians(lat0))
    ky = 110.57
    return (np.asarray(lon) - lon0) * kx, (np.asarray(lat) - lat0) * ky


def radius_km(lat, lon, centre):
    """Distance to the centre, in km."""
    x, y = local_xy(lat, lon, centre)
    return np.hypot(x, y)


def calibrate_rings(r_km, pop, ring_pop):
    """Boundary radii that reproduce each ring's published population.

    Sorts cells by distance to the centre and cuts where the cumulative
    population reaches each ring's total.

    Returns:
        bounds (list[float]): upper radius of each ring, in km.
        achieved (list[float]): population actually captured per ring. It does
            not match the target exactly, because real rings are unions of
            communes rather than circles — the difference measures the fit error.
    """
    r_km, pop = np.asarray(r_km), np.asarray(pop)
    order = np.argsort(r_km)
    r_sorted, cum = r_km[order], np.cumsum(pop[order])

    bounds, achieved, target_cum = [], [], 0.0
    for target in ring_pop.values():
        target_cum += target
        i = min(int(np.searchsorted(cum, target_cum)), len(cum) - 1)
        bounds.append(float(r_sorted[i]))
        achieved.append(float(cum[i] - (target_cum - target)))
    return bounds, achieved


def assign_ring(r_km, bounds, names):
    """Ring of each cell, from the boundary radii."""
    idx = np.searchsorted(np.asarray(bounds), np.asarray(r_km), side="left")
    return np.asarray(names)[np.clip(idx, 0, len(names) - 1)]


def zone_side(r_km, resolution=DEFAULT_RESOLUTION):
    """Zone side (in 1 km cells) of each point, according to distance.

    Points beyond the last radius in the table get NaN — they fall outside the clip.
    """
    r_km = np.asarray(r_km, dtype=float)
    side = np.full(r_km.shape, np.nan)
    prev = 0.0
    for r_max, s in resolution:
        side[(r_km >= prev) & (r_km < r_max)] = s
        prev = r_max
    return side


def build_zones(cells, centre, resolution=DEFAULT_RESOLUTION, ring_pop=None):
    """Aggregate population cells into zones.

    Parameters:
        cells (DataFrame): columns `lat`, `lon`, `ind` (inhabitants in the cell).
        centre (tuple): (lat, lon) of the city centre.
        resolution (tuple): pairs (maximum radius km, zone side in cells).
        ring_pop (dict | None): population per ring to calibrate the boundaries.
            If None, no ring is assigned.

    Returns:
        zones (DataFrame): one row per zone, with population and centroid.
        cells (DataFrame): the input cells, inside the clip, with `zone_id`,
            `ring` and local coordinates.
        rings (dict | None): diagnostics of the ring calibration.
    """
    cells = cells.copy()
    x, y = local_xy(cells.lat.values, cells.lon.values, centre)
    cells["x"], cells["y"] = x, y
    cells["r"] = np.hypot(x, y)

    side = zone_side(cells.r.values, resolution)
    cells = cells[np.isfinite(side)].copy()
    cells["side"] = side[np.isfinite(side)]

    rings = None
    if ring_pop is not None:
        names = list(ring_pop)
        bounds, achieved = calibrate_rings(cells.r.values, cells.ind.values, ring_pop)
        cells["ring"] = assign_ring(cells.r.values, bounds, names)
        rings = {"names": names, "bounds": bounds, "achieved": achieved,
                 "target": list(ring_pop.values())}
    else:
        cells["ring"] = ""

    gx = np.floor(cells.x.values / cells.side.values).astype(int)
    gy = np.floor(cells.y.values / cells.side.values).astype(int)
    cells["zone_id"] = [f"{int(s)}_{a}_{b}" for s, a, b in
                        zip(cells.side.values, gx, gy)]

    zones = aggregate_zones(cells)
    return zones, cells, rings


def aggregate_zones(cells):
    """Summarise cells into zones, with a population-weighted centroid.

    The centroid is weighted, not geometric, because it is where the zone's
    demand is loaded onto the network: what matters is where people are, not
    where the middle of the box is.
    """
    w = cells["ind"].to_numpy(dtype=float)
    tmp = cells.assign(_lat=cells.lat * w, _lon=cells.lon * w,
                       _x=cells.x * w, _y=cells.y * w)

    zones = (tmp.groupby("zone_id")
             .agg(pop=("ind", "sum"), _lat=("_lat", "sum"), _lon=("_lon", "sum"),
                  _x=("_x", "sum"), _y=("_y", "sum"), side=("side", "first"),
                  n_cells=("ind", "size"))
             .reset_index())

    # dominant ring of the zone, population-weighted: a zone that straddles the
    # boundary belongs to the ring where the people are, not where the cells are.
    ring = (tmp.groupby(["zone_id", "ring"])["ind"].sum().reset_index()
            .sort_values("ind").drop_duplicates("zone_id", keep="last")
            .set_index("zone_id")["ring"])
    zones["ring"] = zones.zone_id.map(ring)

    zones = zones[zones["pop"] > 0].copy()
    for out, acc in (("lat", "_lat"), ("lon", "_lon"), ("x", "_x"), ("y", "_y")):
        zones[out] = zones[acc] / zones["pop"]
    zones = zones.drop(columns=["_lat", "_lon", "_x", "_y"])
    zones["r"] = np.hypot(zones.x, zones.y)
    return zones.sort_values("r").reset_index(drop=True)


def merge_small_zones(zones, cells, min_pop, same_ring=True):
    """Merge zones below `min_pop` into the nearest neighbour.

    Tiny zones make the search more expensive (OD pairs grow with the square of
    the number of zones) without carrying relevant demand. We merge instead of
    discarding, so as not to lose population.

    By default the merge respects the ring: a 3rd-ring zone merged into a 2nd-ring
    one would shift population between rings and corrupt the EMC² OD marginals,
    which are precisely per ring. It only crosses the boundary if there is no
    neighbour in the same ring — and the diagnostics count how often that happened.

    Returns:
        zones, cells: with `zone_id` reassigned.
        stats (dict): merge diagnostics.
    """
    cells = cells.copy()
    remap, n_cross = {}, 0

    while True:
        z = aggregate_zones(cells)
        small = z[z["pop"] < min_pop]
        if small.empty or len(z) < 2:
            break

        src = small.nsmallest(1, "pop").iloc[0]
        pool = z[z.zone_id != src.zone_id]
        same = pool[pool.ring == src.ring]
        if len(same):
            pool = same
        else:
            n_cross += 1

        d = np.hypot(pool.x.values - src.x, pool.y.values - src.y)
        dst = pool.zone_id.values[int(np.argmin(d))]

        m = cells.zone_id == src.zone_id
        cells.loc[m, "zone_id"] = dst
        remap[src.zone_id] = dst

    zones_out = aggregate_zones(cells)
    stats = {"n_merged": len(remap), "n_cross_ring": n_cross,
             "n_zones": len(zones_out), "min_pop": min_pop}
    return zones_out, cells, stats
