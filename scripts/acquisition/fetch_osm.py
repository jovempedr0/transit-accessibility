"""
Fetch the pedestrian network + water barriers from OpenStreetMap via Overpass,
tiled and cached, so the accessibility notebooks can build a walking graph offline.

Only tiles that actually contain a transit stop are fetched (rural empty tiles are
skipped): a population cell can only be "covered" if it lies within the walking radius
of a stop, and network distance >= straight-line distance, so the graph is only needed
around stops. Resumable: existing non-empty, parseable tiles are kept.

Two tiling schemes, and both must survive
-----------------------------------------
This replaces `fetch_brno_osm.py` and `fetch_toulouse_osm.py`, which differed only in
the geometry of the tile grid. The grids are *not* unified, because each notebook
derives a tile's bbox from its filename alone, and 173 Brno + 109 Toulouse tiles are
already on disk:

    Brno, Ostrava origin from the stop bbox minus a margin, STEP 0.10,
                  filename `walk_tile_{a}_{b}.json`   (row, col)
    Toulouse      pinned grid over a fixed S/W/N/E, STEP 0.05,
                  filename `walk_tile_{i}.json`       (row-major single index)

Renaming either would break the notebook that reads it, for no gain. A new city uses
the `"rowcol"` scheme.

The geometry itself lives in `loadmodel.osm_tiles` — this script writes the tiles and
the accessibility notebooks read them back, so a second copy of the origin here is how
the cache and its reader would drift apart.

Beware of *truncated* tiles: a partial Overpass response is still valid JSON, so it is
kept by the resume logic while leaving a hole in the walking graph (population cells
there end up hundreds of metres from the nearest graph node and read as "uncovered").
The run prints each tile's way count — in a dense core expect ~5-14k ways; a central
tile with ~1k is truncated. Force a re-fetch with `--refetch`.

Run:  python scripts/acquisition/fetch_osm.py --city Ostrava
      python scripts/acquisition/fetch_osm.py --city Toulouse --refetch 52 53 54
"""
import argparse
import json
import sys
import time

import numpy as np
import pandas as pd
import requests

from loadmodel import paths
from loadmodel.osm_tiles import GRIDS

UA = {'User-Agent': 'ENAC-transit-internship/1.0 (research; <your-email>)'}
ENDPOINTS = [
    'https://overpass-api.de/api/interpreter',
    'https://overpass.kumi.systems/api/interpreter',
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
]
EXCL = 'motorway|motorway_link|trunk|trunk_link|construction|proposed|raceway'


def overpass(query, timeout=180, tries=4):
    """POST an Overpass query, rotating endpoints with exponential backoff."""
    for attempt in range(tries):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            r = requests.post(url, data={'data': query}, headers=UA, timeout=timeout + 30)
            if r.status_code == 200:
                return r.json()
            print(f'  {url} -> HTTP {r.status_code}')
        except Exception as e:  # noqa: BLE001
            print(f'  {url} -> {type(e).__name__}: {e}')
        time.sleep(5 * (attempt + 1))
    return None


def _walk_query(s, w, n, e):
    return (f'[out:json][timeout:180];way["highway"]["highway"!~"{EXCL}"]'
            f'["foot"!~"no|private"]["access"!~"private|no"]'
            f'({s:.4f},{w:.4f},{n:.4f},{e:.4f});out geom qt;')


def _fetch(dst, query, label, refetch=False, timeout=180):
    """Return (fetched, cached, failed) for one tile."""
    if not refetch and dst.exists() and dst.stat().st_size > 0:
        try:
            json.load(open(dst))
            return 0, 1, 0
        except Exception:  # noqa: BLE001
            pass
    print(label)
    data = overpass(query, timeout=timeout)
    if data is None:
        print('  FAILED (will retry on next run)')
        return 0, 0, 1
    json.dump(data, open(dst, 'w'))
    print(f'  {len(data.get("elements", [])):,} ways')
    time.sleep(1.5)
    return 1, 0, 0


def _read_stops(city):
    """Return (all stops, physical stops) — the two are used for different things.

    The grid origin comes from the bbox of *all* stop rows, but tile membership from
    physical stops only. That asymmetry is not a tidy-up candidate: it is what
    `fetch_brno_osm.py` did, and the Brno notebook reconstructs each tile's bbox from
    the same unfiltered min. Filtering before taking the min would shift the origin,
    renumber every tile, and orphan the 173 files already on disk.
    """
    p = paths.city(city)
    if p.gtfs_is_parquet:
        s = pd.read_parquet(p.gtfs_static / 'stops.parquet')
    else:
        s = pd.read_csv(p.gtfs_static / 'stops.txt', encoding='utf-8-sig', low_memory=False)
    s.columns = [c.lower() for c in s.columns]
    phys = s
    if 'location_type' in s:
        phys = s[s['location_type'].astype(str).isin(('0', '0.0', 'nan'))]
    return s, phys.dropna(subset=['stop_lat', 'stop_lon'])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--city', required=True, choices=tuple(GRIDS))
    ap.add_argument('--refetch', nargs='*', type=int, default=[],
                    help='tile indices (naming="index") to force re-fetch')
    args = ap.parse_args(argv)

    g = GRIDS[args.city]
    out = paths.city(args.city).osm / g.subdir
    out.mkdir(parents=True, exist_ok=True)
    allst, sp = _read_stops(args.city)

    if g.pinned is not None:
        S, W, N, E = g.pinned
    else:
        S = allst.stop_lat.min() - g.margin
        W = allst.stop_lon.min() - g.margin
        N = allst.stop_lat.max() + g.margin
        E = allst.stop_lon.max() + g.margin
    print(f'{args.city}: {len(sp):,} physical stops | grid {S:.4f},{W:.4f},{N:.4f},{E:.4f} '
          f'STEP={g.step} naming={g.naming}')

    done = cached = failed = 0
    if g.naming == 'index':
        # every tile on the pinned grid, row-major — the notebook asserts the count
        lats, lons = np.arange(S, N, g.step), np.arange(W, E, g.step)
        ncol, refetch = len(lons), set(args.refetch)
        print(f'{len(lats) * ncol} tiles ({len(lats)} x {ncol})'
              + (f' | forcing re-fetch of {sorted(refetch)}' if refetch else ''))
        for i in range(len(lats) * ncol):
            a, b = divmod(i, ncol)
            s, w = lats[a], lons[b]
            n, e = min(s + g.step, N), min(w + g.step, E)
            d, c, f = _fetch(out / f'walk_tile_{i}.json', _walk_query(s, w, n, e),
                             f'[{i}] walk tile {s:.3f},{w:.3f},{n:.3f},{e:.3f}',
                             refetch=i in refetch)
            done, cached, failed = done + d, cached + c, failed + f
    else:
        # only tiles containing a stop, indexed off the grid origin
        ix = ((sp.stop_lat - S) // g.step).astype(int)
        iy = ((sp.stop_lon - W) // g.step).astype(int)
        tiles = sorted(set(zip(ix, iy)))
        print(f'{len(tiles)} tiles to fetch')
        for k, (a, b) in enumerate(tiles):
            s, w = S + a * g.step, W + b * g.step
            n, e = min(s + g.step, N), min(w + g.step, E)
            d, c, f = _fetch(out / f'walk_tile_{a}_{b}.json', _walk_query(s, w, n, e),
                             f'[{k + 1}/{len(tiles)}] walk tile ({a},{b}) '
                             f'{s:.3f},{w:.3f},{n:.3f},{e:.3f}')
            done, cached, failed = done + d, cached + c, failed + f
    print(f'pedestrian tiles: {done} fetched, {cached} cached, {failed} failed')

    # --- water barriers, one file per 0.2 deg tile -------------------------
    if not g.barriers:
        print('barrier tiles: skipped for this city')
        print('DONE' if failed == 0 else 'INCOMPLETE — re-run to fetch the missing tiles')
        return 1 if failed else 0
    bstep = 0.20
    bt = sorted({(int((la - S) // bstep), int((lo - W) // bstep))
                 for la, lo in zip(sp.stop_lat, sp.stop_lon)})
    bdone = bcached = 0
    for a, b in bt:
        s, w = S + a * bstep, W + b * bstep
        n, e = min(s + bstep, N), min(w + bstep, E)
        q = (f'[out:json][timeout:120];'
             f'(way["waterway"~"river|canal"]({s:.4f},{w:.4f},{n:.4f},{e:.4f});'
             f'way["natural"="water"]({s:.4f},{w:.4f},{n:.4f},{e:.4f}););out geom qt;')
        d, c, _ = _fetch(out / f'barriers_{a}_{b}.json', q,
                         f'barrier tile ({a},{b})', timeout=120)
        bdone, bcached = bdone + d, bcached + c
    print(f'barrier tiles: {bdone} fetched, {bcached} cached')
    print('DONE' if failed == 0 else 'INCOMPLETE — re-run to fetch the missing tiles')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
