"""
Build a city's 1 km population grid from the **Eurostat census 2021 grid**
(ETRS89-LAEA, 1 km) — the single source shared by every city in the comparison.

Why not a national product (INSEE Filosofi 200 m for France, which exists and is used
in `1_public_transport_toulouse.ipynb`)? Because `1_accessibility.ipynb` compares cities
cell for cell, and only the Eurostat grid exists for all of them at the same vintage and
resolution: same grid, same year, same walking radii -> the Ginis, coverage rates and
Moran's I are commensurable. The finer INSEE analysis stays in its own notebook.

Replaces `build_pop_1km_toulouse.py`. The bbox of each city lives in
`loadmodel.study_area`, shared with `netex_to_gtfs.py` so a city's grid and its feed
can never be built to different extents.

Outputs (in `data/<city>/pop/`):
  * `pop_1km_<city>.parquet` — lat, lon, ind (cell centroid + inhabitants), populated
    cells only, over a bbox comfortably containing the NUTS-3 region;
  * `NUTS_L3_2021.geojson`   — NUTS level-3 boundaries (downloaded once), used by the
    notebook to clip to the region.

Run:  python scripts/processing/build_pop_1km.py --city Ostrava
"""
import argparse
import sys
import urllib.request
from pathlib import Path

import pandas as pd

from loadmodel import paths, study_area

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'notebooks' / 'src'))
from utils_bike_analysis import laea_inv  # noqa: E402

# The Eurostat census grid is a Europe-wide file, downloaded once for the Brno work and
# never moved: `build_pop_1km_toulouse.py` already read it from here, and relocating it
# would break the historical script without making the file any less Europe-wide.
ESTAT = ROOT / 'data' / 'Brno' / 'pop' / 'ESTAT_Census_2021_V3.parquet'
NUTS_URL = ('https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/'
            'NUTS_RG_01M_2021_4326_LEVL_3.geojson')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--city', required=True, choices=tuple(study_area.AREAS))
    args = ap.parse_args(argv)

    sa = study_area.area(args.city)
    p = paths.city(args.city)
    out = p.pop
    if not ESTAT.exists():
        sys.exit(f'missing {ESTAT} — unzip Eurostat_Census-GRID_2021_V3.zip first')
    out.mkdir(parents=True, exist_ok=True)
    S, W, N, E = sa.bbox

    df = pd.read_parquet(ESTAT, columns=['GRD_ID', 'T'])
    ne = df['GRD_ID'].str.extract(r'N(\d+)E(\d+)').astype(float)
    # GRD_ID carries the SW corner in EPSG:3035; + 500 m -> cell centroid
    lat, lon = laea_inv(ne[1].to_numpy() + 500, ne[0].to_numpy() + 500)

    keep = ((lat >= S) & (lat <= N) & (lon >= W) & (lon <= E) & (df['T'].to_numpy() > 0))
    pop = pd.DataFrame({'lat': lat[keep], 'lon': lon[keep],
                        'ind': df['T'].to_numpy()[keep].astype(float)})
    pop.to_parquet(p.pop_grid)
    print(f'{args.city} ({sa.region_label}) bbox {S},{W},{N},{E}')
    print(f'{len(pop):,} populated 1 km cells | {pop.ind.sum():,.0f} inhabitants '
          f'-> {p.pop_grid}')

    nuts = out / 'NUTS_L3_2021.geojson'
    if not nuts.exists():
        urllib.request.urlretrieve(NUTS_URL, nuts)
        print('downloaded', nuts)
    else:
        print('cached', nuts)
    print('DONE')


if __name__ == '__main__':
    sys.exit(main())
