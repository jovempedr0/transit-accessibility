"""Zoning quality metrics.

Aggregating cells into zones is a controlled loss of information: demand is
loaded at the zone centroid rather than where people actually are. These
functions measure that loss, so that the choices of resolution and merge
threshold come from comparison rather than intuition.

The decisive quantity is not the geographic displacement itself but the **error
in network access**: if the zone centroid is at a different distance from the
nearest stop than the cells it represents, the model gives the zone access it
does not have (or denies access it does have).
"""
import numpy as np
import pandas as pd


def nearest_stop_km(x, y, sx, sy, chunk=512):
    """Distance from each point to the nearest stop, in km.

    Straight line, not the pedestrian network: here the quantity is used to
    compare zonings against each other, and the straight-line bias is identical
    across them, so it cancels out. The project's accessibility work uses the
    OSM pedestrian network, which is the right one for measuring absolute
    coverage.
    """
    x, y = np.asarray(x, float), np.asarray(y, float)
    out = np.empty(len(x))
    for i in range(0, len(x), chunk):
        d = np.hypot(x[i:i + chunk, None] - sx[None, :],
                     y[i:i + chunk, None] - sy[None, :])
        out[i:i + chunk] = d.min(axis=1)
    return out


def wstat(v, w, q=0.95):
    """Mean and `q`-quantile, both weighted by `w` (population)."""
    v, w = np.asarray(v, float), np.asarray(w, float)
    order = np.argsort(v)
    cw = np.cumsum(w[order]) / w.sum()
    i = min(int(np.searchsorted(cw, q)), len(v) - 1)
    return float(np.average(v, weights=w)), float(v[order][i])


def zoning_distortion(zones, cells, stops_xy, d_cell):
    """Distortion introduced by a zoning.

    Parameters:
        zones (DataFrame): columns `zone_id`, `x`, `y`.
        cells (DataFrame): columns `zone_id`, `x`, `y`, `ind`.
        stops_xy (tuple): arrays (sx, sy) of stops in local km.
        d_cell (ndarray): distance from each cell to the nearest stop, aligned
            with `cells` — the reference against which the error is measured.

    Returns:
        dict: displacement and access error, weighted mean and p95.
    """
    sx, sy = stops_xy
    zc = zones.set_index("zone_id")
    cx = zc.x.reindex(cells.zone_id).to_numpy()
    cy = zc.y.reindex(cells.zone_id).to_numpy()
    w = cells.ind.to_numpy(float)

    disp_mean, disp_p95 = wstat(np.hypot(cells.x.to_numpy() - cx,
                                         cells.y.to_numpy() - cy), w)

    d_zone = nearest_stop_km(zc.x.to_numpy(), zc.y.to_numpy(), sx, sy)
    d_zone_cell = pd.Series(d_zone, index=zc.index).reindex(
        cells.zone_id).to_numpy()
    acc_mean, acc_p95 = wstat(np.abs(d_zone_cell - d_cell), w)

    return {"desloc_med": disp_mean, "desloc_p95": disp_p95,
            "acesso_med": acc_mean, "acesso_p95": acc_p95}


def ring_drift(zones, base_ring):
    """Largest percentage change in a ring's population relative to the reference.

    Guards the anchor: the EMC² OD marginals and modal shares are published per
    ring, so each ring's population has to keep matching.
    """
    if base_ring is None or not len(base_ring):
        return 0.0
    now = zones.groupby("ring")["pop"].sum()
    return float((now - base_ring).abs().div(base_ring).max() * 100)
