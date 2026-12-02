"""Build a city's zone system and write it to `processed/`.

Usage:
    python scripts/run_build_zones.py Toulouse

Outputs:
    data/<city>/processed/zones.parquet      one row per zone
    data/<city>/processed/cell_zone.parquet  1 km cell -> zone
"""
import argparse

import pandas as pd

from loadmodel import paths, zones as Z

POP_FILE = {"Toulouse": "pop_1km_toulouse.parquet", "Brno": "pop_1km_brno.parquet"}
CENTRE = {"Toulouse": Z.TOULOUSE_CENTRE, "Brno": (49.1951, 16.6068)}  # nám. Svobody
RING_POP = {"Toulouse": Z.EMC2_RING_POP, "Brno": None}  # Brno has no equivalent


def main(city_name):
    cp = paths.city(city_name).ensure()
    cells = pd.read_parquet(cp.pop / POP_FILE[city_name])
    print(f"cells in grid    : {len(cells):,}  ({cells.ind.sum():,.0f} inhabitants)")

    zones, cells_out, rings = Z.build_zones(
        cells, centre=CENTRE[city_name], ring_pop=RING_POP[city_name])

    print(f"inside the clip   : {len(cells_out):,} cells  "
          f"({cells_out.ind.sum():,.0f} inhabitants)")
    print(f"zones before merging: {len(zones):,}")

    zones, cells_out, st = Z.merge_small_zones(
        zones, cells_out, min_pop=Z.DEFAULT_MERGE_MIN_POP)
    print(f"merge (pop < {Z.DEFAULT_MERGE_MIN_POP}): {st['n_merged']} zones "
          f"merged, {st['n_cross_ring']} crossing a ring")

    if rings:
        print("\nrings calibrated by population:")
        for name, b, got, tgt in zip(rings["names"], rings["bounds"],
                                     rings["achieved"], rings["target"]):
            print(f"  {name:<12} r < {b:5.1f} km   pop {got:>9,.0f}  "
                  f"(EMC² {tgt:>9,.0f}, error {100 * (got - tgt) / tgt:+5.1f}%)")

    print(f"\nzones      : {len(zones):,}")
    print(f"OD pairs   : {len(zones) ** 2:,}")
    print("\nper ring:")
    print(zones.groupby("ring").agg(zonas=("zone_id", "size"), pop=("pop", "sum"),
                                    pop_media=("pop", "mean")).round(0).to_string())
    print("\npopulation per zone:")
    print(zones["pop"].describe([.1, .5, .9]).round(0).to_string())

    zones.to_parquet(cp.processed / "zones.parquet", index=False)
    cols = ["lat", "lon", "ind", "x", "y", "r", "ring", "zone_id"]
    cells_out[cols].to_parquet(cp.processed / "cell_zone.parquet", index=False)
    print(f"\nsaved: {cp.processed / 'zones.parquet'}")
    print(f"saved: {cp.processed / 'cell_zone.parquet'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("city", choices=paths.CITIES)
    main(ap.parse_args().city)
