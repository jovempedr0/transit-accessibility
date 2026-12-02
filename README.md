# Walking access to public transport — Toulouse, Brno, Ostrava

A like-for-like comparison of how well three European public-transport networks reach
the people who live around them: **who can walk to a stop, how evenly service is spread,
and where the access deserts are.** Built from open data (GTFS / NeTEx timetables,
OpenStreetMap, Eurostat census grid) during a research internship at ENAC (Toulouse).

| Toulouse | Brno | Ostrava |
|---|---|---|
| ![Toulouse accessibility classes](docs/figures/toulouse_accessibility_classes_map.png) | ![Brno accessibility classes](docs/figures/brno_accessibility_classes_map.png) | ![Ostrava accessibility classes](docs/figures/ostrava_accessibility_classes_map.png) |

## Key findings

| | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Population within walking range of a stop | 91.5 % | 91.0 % | 87.0 % |
| …covered by the high-frequency backbone alone | 41.5 % | 80.0 % | 65.1 % |
| Gini of departures per inhabitant | 0.614 | 0.530 | 0.532 |
| Service reached by the least-served 50 % | 8.2 % | 12.8 % | 11.6 % |

- **Coverage rate alone is a weak indicator.** The three cities land within 4.5 pp of each
  other, yet the best-covered (Toulouse) is the least equitable.
- **Architecture, not size, sets equity.** Brno and Ostrava, both tram-and-trolleybus
  networks, have near-identical Ginis despite different populations.
- **Backbone capillarity beats frequency.** Brno's 633 backbone stops reach 80 % of
  residents; Toulouse's 119 reach 41.5 %, so half of Toulouse depends on bus interchange.
- **Data checks matter more than models.** A feed-scope mismatch inflated Ostrava's
  access deserts from 0.03 % to 10.46 % of the population; it is now tested for explicitly.

Full method, robustness tests (7 LISA specifications × 4 study-area radii, FDR control)
and limitations: [**docs/accessibility_report.md**](docs/accessibility_report.md).

## Methods at a glance

- **Population:** Eurostat 2021 census grid (1 km), 10 km radius around each centre.
- **Walking distance:** shortest paths on the OSM pedestrian network, not straight lines.
- **Service:** scheduled departures over a 21-day, day-of-week-balanced window.
- **Composite score:** AHP-weighted multi-criteria score (proximity / service / backbone),
  population-weighted quartile classes.
- **Spatial statistics:** Global Moran's I, LISA clusters with false-discovery-rate control.
- **Equity:** Lorenz curves and Gini coefficients.
- **Ostrava** publishes no GTFS, so its feed is built from NeTEx (`scripts/processing/netex_to_gtfs.py`).

## Repository map

```
loadmodel/          shared library: city paths, data sources, OSM tiles, study areas, zoning
scripts/
  acquisition/      download static GTFS, poll GTFS-Realtime and bike-share feeds, fetch OSM
  processing/       consolidate snapshots to parquet, NeTEx→GTFS, population grid
  services/         systemd user units for continuous collection on a server
  studies/          sensitivity studies for the zoning used by the load model
notebooks/
  */1_accessibility.ipynb   the accessibility analysis, one per city
  ToulouseAnalysis/         Toulouse network and bike-share explorations
  src/                      analysis helpers (accessibility, figures, plot style)
docs/               report, figures, references
```

## Reproduce

Python ≥ 3.11.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
```

Data is not versioned (~1.3 GB) and is rebuilt by the scripts. See
[scripts/README.md](scripts/README.md) for the full pipeline; in short:

```bash
CITY=Toulouse   # or Brno, Ostrava
python scripts/acquisition/download_static.py --city $CITY
python scripts/processing/netex_to_gtfs.py   --city $CITY   # Ostrava only
python scripts/processing/build_pop_1km.py   --city $CITY
python scripts/acquisition/fetch_osm.py      --city $CITY
```

then run `notebooks/<City>Analysis/1_accessibility.ipynb` top to bottom.
`scripts/acquisition/fetch_osm.py` sends a User-Agent to the Overpass API: replace
`<your-email>` with your own contact, as the OSM usage policy asks.

## Data sources

Timetables from Tisséo (Toulouse), IDS JMK (Brno) and ODIS (Ostrava) open-data portals;
© OpenStreetMap contributors (ODbL); population © Eurostat GEOSTAT 2021 census grid.

## Licence

Code: [MIT](LICENSE). Report and figures in `docs/`: [CC BY 4.0](docs/LICENSE).
