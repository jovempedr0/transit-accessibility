"""Comparative study of the zone merge threshold.

Merging small zones trades computational cost for spatial distortion. The
threshold should not come from guesswork, so we sweep several and measure what
merging actually costs:

  cost          number of zones and OD pairs (the search scales with the square)
  displacement  distance from the cell to the centroid of the zone representing it
  access        error in the distance to the nearest stop, which is what
                determines whether the zone has network access — the distortion
                that really matters for a load model
  anchor        drift in each ring's population, which has to keep matching the
                EMC² for the OD marginals to hold

Usage:
    python scripts/study_zone_threshold.py Toulouse
"""
import argparse

import numpy as np
import pandas as pd

from loadmodel import paths, zones as Z

THRESHOLDS = (0, 100, 250, 500, 750, 1000, 1500, 2000)
POP_FILE = {"Toulouse": "pop_1km_toulouse.parquet", "Brno": "pop_1km_brno.parquet"}
CENTRE = {"Toulouse": Z.TOULOUSE_CENTRE, "Brno": (49.1951, 16.6068)}
RING_POP = {"Toulouse": Z.EMC2_RING_POP, "Brno": None}


def nearest_stop_km(x, y, sx, sy, chunk=512):
    """Distance to the nearest point of the stop set, in km.

    Straight line, not the pedestrian network: here the quantity is used to
    compare zonings against each other, and the straight-line bias is the same
    across them, so it cancels out.
    """
    out = np.empty(len(x))
    for i in range(0, len(x), chunk):
        d = np.hypot(x[i:i + chunk, None] - sx[None, :],
                     y[i:i + chunk, None] - sy[None, :])
        out[i:i + chunk] = d.min(axis=1)
    return out


def wstat(v, w):
    """Population-weighted mean and p95."""
    v, w = np.asarray(v, float), np.asarray(w, float)
    mean = float(np.average(v, weights=w))
    order = np.argsort(v)
    cw = np.cumsum(w[order]) / w.sum()
    return mean, float(v[order][np.searchsorted(cw, 0.95)])


def main(city_name):
    cp = paths.city(city_name)
    cells0 = pd.read_parquet(cp.pop / POP_FILE[city_name])
    zones0, cells0, rings = Z.build_zones(cells0, centre=CENTRE[city_name],
                                          ring_pop=RING_POP[city_name])

    stops = pd.read_parquet(cp.processed / "stops.parquet")
    sx, sy = Z.local_xy(stops.stop_lat.values, stops.stop_lon.values,
                        CENTRE[city_name])

    # distance from the cell itself to the nearest stop: the reference
    d_cell = nearest_stop_km(cells0.x.values, cells0.y.values, sx, sy)
    base_ring = zones0.groupby("ring")["pop"].sum()

    rows = []
    for t in THRESHOLDS:
        if t == 0:
            zones, cells = zones0, cells0
            st = {"n_merged": 0, "n_cross_ring": 0}
        else:
            zones, cells, st = Z.merge_small_zones(zones0, cells0, min_pop=t)

        zc = zones.set_index("zone_id")
        cx = zc.x.reindex(cells.zone_id).to_numpy()
        cy = zc.y.reindex(cells.zone_id).to_numpy()

        # displacement: cell -> centroid of the zone representing it
        disp = np.hypot(cells.x.values - cx, cells.y.values - cy)
        disp_mean, disp_p95 = wstat(disp, cells.ind.values)

        # access falsification: error in the distance to the nearest stop
        d_zone = nearest_stop_km(zc.x.values, zc.y.values, sx, sy)
        d_zone_per_cell = pd.Series(d_zone, index=zc.index).reindex(
            cells.zone_id).to_numpy()
        acc_err = np.abs(d_zone_per_cell - d_cell)
        acc_mean, acc_p95 = wstat(acc_err, cells.ind.values)

        # anchor drift: largest relative change in population between rings
        drift = 0.0
        if RING_POP[city_name]:
            r_now = zones.groupby("ring")["pop"].sum()
            drift = float((r_now - base_ring).abs().div(base_ring).max() * 100)

        rows.append(dict(limiar=t, zonas=len(zones), pares=len(zones) ** 2,
                         fundidas=st["n_merged"], cruza_coroa=st["n_cross_ring"],
                         desloc_med=disp_mean, desloc_p95=disp_p95,
                         acesso_med=acc_mean, acesso_p95=acc_p95,
                         deriva_coroa=drift))

    df = pd.DataFrame(rows)
    df["pares_rel"] = 100 * df.pares / df.pares.iloc[0]

    print(f"\n{city_name} — {len(cells0):,} cells, "
          f"{cells0.ind.sum():,.0f} inhabitants, {len(stops):,} stops")
    print("cell->nearest stop distance: "
          f"mean {np.average(d_cell, weights=cells0.ind.values):.2f} km\n")

    show = df[["limiar", "zonas", "pares_rel", "fundidas", "cruza_coroa",
               "desloc_med", "desloc_p95", "acesso_med", "acesso_p95",
               "deriva_coroa"]]
    print(show.to_string(index=False, float_format=lambda v: f"{v:7.3f}"))
    print("\nlimiar      minimum zone population (inhabitants)")
    print("pares_rel   OD pairs as % of the unmerged zoning")
    print("desloc_*    km from the cell to its zone centroid (pop.-weighted)")
    print("acesso_*    km of error in the distance to the nearest stop")
    print("deriva_*    largest % change in a ring's population")

    out = paths.results_dir() / f"{city_name.lower()}_zone_threshold_study.csv"
    df.to_csv(out, index=False)
    print(f"\nsaved: {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("city", choices=paths.CITIES)
    main(ap.parse_args().city)
