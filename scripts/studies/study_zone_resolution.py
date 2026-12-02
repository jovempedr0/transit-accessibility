"""Joint study of base resolution × merge threshold for the zoning.

The threshold study showed that merging is not the main source of distortion —
the base resolution is. Here we sweep both together, because they interact: a
wider fine core generates many small zones, which merging then removes.

The comparison criterion is the cost × distortion frontier. Configurations with a
similar number of zones are directly comparable: among them, the best is the one
that represents network access with the least error.

`1 km puro` (pure 1 km) serves as the floor: the zone is the cell itself, the
distortion is zero by construction and the cost is prohibitive (7.6 M OD pairs).
It anchors the scale of the others.

Usage:
    python scripts/study_zone_resolution.py Toulouse
"""
import argparse

import numpy as np
import pandas as pd

from loadmodel import diagnostics as D, paths, zones as Z

CONFIGS = {
    "1 km puro":      ((30.0, 1),),
    "núcleo 3 km":    ((3.0, 1), (10.0, 2), (30.0, 4)),
    "atual (5 km)":   ((5.0, 1), (15.0, 2), (30.0, 4)),
    "núcleo 8 km":    ((8.0, 1), (20.0, 2), (30.0, 4)),
    "núcleo 10 km":   ((10.0, 1), (20.0, 2), (30.0, 4)),
    "gradiente":      ((5.0, 1), (10.0, 2), (20.0, 3), (30.0, 4)),
    "grad. estend.":  ((8.0, 1), (16.0, 2), (24.0, 3), (30.0, 4)),
}
MERGE_THRESHOLDS = (0, 500)

POP_FILE = {"Toulouse": "pop_1km_toulouse.parquet", "Brno": "pop_1km_brno.parquet"}
CENTRE = {"Toulouse": Z.TOULOUSE_CENTRE, "Brno": (49.1951, 16.6068)}
RING_POP = {"Toulouse": Z.EMC2_RING_POP, "Brno": None}


def main(city_name):
    cp = paths.city(city_name)
    grid = pd.read_parquet(cp.pop / POP_FILE[city_name])
    stops = pd.read_parquet(cp.processed / "stops.parquet")
    sx, sy = Z.local_xy(stops.stop_lat.values, stops.stop_lon.values,
                        CENTRE[city_name])

    # Ring reference: the population per ring assigned **per cell**, which is the
    # ground truth (it matches the EMC² by construction of the calibration). Using
    # one of the candidate zonings as the reference would bias the comparison in
    # its favour.
    _, c_ref, _ = Z.build_zones(grid, centre=CENTRE[city_name],
                                ring_pop=RING_POP[city_name])
    base_ring = (c_ref.groupby("ring")["ind"].sum()
                 if RING_POP[city_name] else None)

    rows = []
    for label, res in CONFIGS.items():
        z0, c0, _ = Z.build_zones(grid, centre=CENTRE[city_name],
                                  resolution=res, ring_pop=RING_POP[city_name])
        d_cell = D.nearest_stop_km(c0.x.values, c0.y.values, sx, sy)

        for t in MERGE_THRESHOLDS:
            if t == 0:
                z, c, st = z0, c0, {"n_merged": 0, "n_cross_ring": 0}
            else:
                z, c, st = Z.merge_small_zones(z0, c0, min_pop=t)

            m = D.zoning_distortion(z, c, (sx, sy), d_cell)
            rows.append(dict(config=label, limiar=t, zonas=len(z),
                             pares_M=len(z) ** 2 / 1e6,
                             fundidas=st["n_merged"],
                             cruza=st["n_cross_ring"],
                             deriva=D.ring_drift(z, base_ring), **m))
            print(f"  {label:<15} threshold {t:<5} -> {len(z):>5} zones", flush=True)

    df = pd.DataFrame(rows)

    print(f"\n{city_name} — {len(grid):,} cells in the grid, {len(stops):,} stops")
    print("actual cell->stop distance: mean "
          f"{np.average(D.nearest_stop_km(c_ref.x.values, c_ref.y.values, sx, sy), weights=c_ref.ind.values):.2f} km\n")

    cols = ["config", "limiar", "zonas", "pares_M", "fundidas", "cruza",
            "acesso_med", "acesso_p95", "desloc_med", "deriva"]
    print("--- sorted by number of zones (cost x distortion frontier) ---")
    print(df.sort_values("zonas")[cols].to_string(
        index=False, float_format=lambda v: f"{v:7.3f}"))

    out = paths.results_dir() / f"{city_name.lower()}_zone_resolution_study.csv"
    df.to_csv(out, index=False)
    print(f"\nsaved: {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("city", choices=paths.CITIES)
    main(ap.parse_args().city)
