"""Accessibility analysis infrastructure — the part shared by all three cities.

The `*/1_accessibility.ipynb` notebooks for Brno, Toulouse and Ostrava were copies of
one another: ~43k characters of code each, of which only the data path, the NUTS code,
the clip centre, the `route_type` map and the figure file prefix actually changed.
Everything else — reading the GTFS, clipping the population grid, building the
pedestrian graph, folium maps, the sensitivity sweep — was the same code in triplicate,
with the three copies already drifting in details (`location_type == 0` in one,
`astype(str) == '0'` in another) without the difference meaning anything.

What lives here is **infrastructure**: reading, clipping, projecting, measuring
distance, building maps. What does **not** live here is the method: the coverage rule,
the Gini, the AHP weights and the LISA stay written in the notebook, where they can be
read and discussed. That is the split — if a line answers "how does the data arrive",
it comes here; if it answers "what are we measuring", it stays there.

Two choices worth recording:

* `net_feats` was removed. All three notebooks built a simplified GeoJSON of the
  pedestrian network (one Douglas-Peucker per way, over ~400k ways) and none of them
  used it afterwards. Pure start-up cost.
* Stops are never deduplicated by name. Same-name platforms sit a few metres apart and
  their departures add up at the same point, so coverage, Gini and LISA do not notice.
  Stop *counts* do notice, and a lot — see the granularity note in the notebook.
"""
import json
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

import folium
import networkx as nx
import numpy as np
import pandas as pd
from matplotlib.path import Path as MplPath

from loadmodel import osm_tiles, paths, study_area
from utils_bike_analysis import (_hav, gini, lorenz_points,
                                 net_accessible_capacity, net_dist_to_stations)
from utils_transport_public import (bh_threshold, carreaux_geojson, departures_in_window,
                                    grid_neighbours, lisa_quadrants, moran_lisa,
                                    service_days, window_dates, window_profile)

EARTH_D_M = 12_742_000            # mean Earth diameter, in metres
M_PER_DEG_LAT = 111_320.0

#: Eurostat NUTS level 3 grid — the source of the regional outline for any European
#: city in the comparison, downloaded once and cached per city.
NUTS_URL = ("https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/"
            "NUTS_RG_01M_2021_4326_LEVL_3.geojson")


# =============================================================================
# Geometry
# =============================================================================

def haversine_km(lat, lon, centre) -> np.ndarray:
    """
    Distance in km from each `(lat, lon)` point to a single `centre`.

    Vectorised version of `_hav` in `utils_bike_analysis`, which is scalar: here the
    inputs are whole columns of a grid with tens of thousands of cells.

    Parameters:
        lat, lon: arrays (or scalars) in degrees.
        centre (tuple): `(lat0, lon0)` in degrees.

    Returns:
        np.ndarray: distances in kilometres.
    """
    lat0, lon0 = centre
    p = np.pi / 180
    a = (0.5 - np.cos((lat0 - np.asarray(lat)) * p) / 2
         + np.cos(np.asarray(lat) * p) * np.cos(lat0 * p)
         * (1 - np.cos((lon0 - np.asarray(lon)) * p)) / 2)
    return EARTH_D_M * np.arcsin(np.sqrt(a)) / 1000


@dataclass(frozen=True)
class LocalProjection:
    """
    Local equirectangular projection (degrees → metres), anchored at `(lat0, lon0)`.

    Used to measure distances of a few hundred metres inside a 20 km clip. At that
    scale the distortion is irrelevant and it avoids depending on a projection
    library — what matters is that *the same* projection is used for the cells, the
    stops and the graph nodes.
    """
    lat0: float
    lon0: float

    @classmethod
    def centred_on(cls, lat, lon) -> "LocalProjection":
        """Projection centred on the median of the given coordinates (outlier-robust)."""
        return cls(float(np.median(lat)), float(np.median(lon)))

    @property
    def m_per_deg_lon(self) -> float:
        return M_PER_DEG_LAT * np.cos(np.radians(self.lat0))

    def x(self, lon) -> np.ndarray:
        return (np.asarray(lon, float) - self.lon0) * self.m_per_deg_lon

    def y(self, lat) -> np.ndarray:
        return (np.asarray(lat, float) - self.lat0) * M_PER_DEG_LAT

    def xy(self, lon, lat) -> tuple[np.ndarray, np.ndarray]:
        return self.x(lon), self.y(lat)

    def of_stops(self, stops: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """`(x, y)` of a stops table with `stop_lon` / `stop_lat`."""
        return self.x(stops["stop_lon"].to_numpy()), self.y(stops["stop_lat"].to_numpy())


def disc_outline(centre, radius_km, n=90) -> dict:
    """
    GeoJSON of the clip circle, to replace the regional outline on the maps.

    When the analysis runs on a radius instead of the whole administrative region,
    drawing the NUTS boundary is misleading: it suggests everything inside it was
    analysed.
    """
    lat0, lon0 = centre
    theta = np.linspace(0, 2 * np.pi, n + 1)
    dlat = radius_km * 1000 / M_PER_DEG_LAT
    dlon = radius_km * 1000 / (M_PER_DEG_LAT * np.cos(np.radians(lat0)))
    ring = [[lon0 + dlon * np.cos(t), lat0 + dlat * np.sin(t)] for t in theta]
    return {"type": "Feature", "properties": {},
            "geometry": {"type": "Polygon", "coordinates": [ring]}}


# =============================================================================
# Population
# =============================================================================

@dataclass
class StudyPopulation:
    """Clipped population grid, with what the maps need to label themselves."""
    cells: pd.DataFrame                # lat, lon, ind, dist_km
    outline: dict                      # outline to draw (disc or region)
    label: str                         # label for titles
    centre: tuple[float, float]
    radius_km: float | None
    region_outline: dict               # full NUTS outline, always

    @property
    def inhabitants(self) -> float:
        return float(self.cells["ind"].sum())

    def describe(self) -> str:
        return (f"study region: {self.label}\n"
                f"{len(self.cells):,} populated 1 km cells | "
                f"{self.inhabitants:,.0f} inhabitants")


def _nuts_feature(city: str) -> dict:
    """NUTS-3 feature of the city's region, downloading and caching the grid if needed."""
    area = study_area.area(city)
    dst = paths.city(city).pop / "NUTS_L3_2021.geojson"
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(NUTS_URL, dst)
    feats = json.loads(dst.read_text())["features"]
    for f in feats:
        if f["properties"]["NUTS_ID"] == area.nuts_l3:
            return f
    raise ValueError(f"NUTS_ID {area.nuts_l3!r} missing from {dst}")


def _region_mask(feature: dict, lon, lat) -> np.ndarray:
    """Boolean mask of which points fall inside the polygon (or multipolygon)."""
    geom = feature["geometry"]
    rings = (geom["coordinates"] if geom["type"] == "MultiPolygon"
             else [geom["coordinates"]])
    pts = np.c_[np.asarray(lon), np.asarray(lat)]
    inside = np.zeros(len(pts), bool)
    for ring in rings:
        inside |= MplPath(np.array(ring[0])).contains_points(pts)
    return inside


def load_region_cells(city: str) -> tuple[pd.DataFrame, dict]:
    """
    1 km grid cells inside the administrative region, and its outline.

    Clipping by the NUTS boundary comes **before** any radius clip, and it is not a
    detail: a rectangular box around Brno pulls in residents of Vysočina, Zlín and
    Austria, who have no IDS JMK stop at all and would enter the count as uncovered
    population.

    Returns:
        (cells, feature): `cells` with `lat`, `lon`, `ind`; `feature` the NUTS GeoJSON.
    """
    feature = _nuts_feature(city)
    cells = pd.read_parquet(paths.city(city).pop_grid)
    inside = _region_mask(feature, cells["lon"].to_numpy(), cells["lat"].to_numpy())
    return cells[inside].reset_index(drop=True), feature


def load_population(city: str, radius_km: float | None = -1.0) -> StudyPopulation:
    """
    Population grid of the study area.

    Parameters:
        city (str): 'Brno', 'Toulouse' or 'Ostrava'.
        radius_km (float | None): clip radius in km. The default `-1.0` means
            "the radius declared in `loadmodel.study_area`"; `None` turns the clip off
            and returns the whole administrative region.

    Returns:
        StudyPopulation
    """
    area = study_area.area(city)
    if radius_km == -1.0:
        radius_km = area.clip_radius_km

    cells, feature = load_region_cells(city)
    cells = cells.assign(dist_km=haversine_km(cells["lat"], cells["lon"], area.centre))

    if radius_km is None:
        return StudyPopulation(cells=cells, outline=feature, label=area.region_label,
                               centre=area.centre, radius_km=None, region_outline=feature)

    cells = cells[cells["dist_km"] <= radius_km].reset_index(drop=True)
    return StudyPopulation(
        cells=cells,
        outline=disc_outline(area.centre, radius_km),
        label=f"{city} study area (R ≤ {radius_km:.0f} km from centre)",
        centre=area.centre, radius_km=radius_km, region_outline=feature)


# =============================================================================
# GTFS
# =============================================================================

@dataclass(frozen=True)
class FeedSpec:
    """
    How a city's feed is read — only the mechanical part.

    `route_type_modes` translates the GTFS `route_type` into the mode name used in the
    analysis; `None` means the table already arrives with a `mode` column (the case
    for Toulouse, normalised by `scripts/processing/build_static_tables.py`).

    `has_calendar` says whether `calendar.txt` has anything in it. Tisséo publishes
    the file empty and Ostrava's NeTEx conversion emits only `calendar_dates`, so for
    those two the service resolution reads only the dates table. Note that **which**
    modes are structuring is not here: that is an analysis decision and stays in the
    notebook.
    """
    route_type_modes: dict[int, str] | None
    has_calendar: bool


FEEDS = {
    "Brno": FeedSpec(
        route_type_modes={0: "Tram", 2: "Regional train", 3: "Bus",
                          4: "Boat", 800: "Trolleybus"},
        has_calendar=True),
    "Ostrava": FeedSpec(
        # Feed built by `scripts/processing/netex_to_gtfs.py` from the CIS JŘ NeTEx;
        # `route_type` follows standard GTFS (11 = trolleybus, not the 800 of the
        # extended spec that IDS JMK uses).
        route_type_modes={0: "Tram", 3: "Bus", 11: "Trolleybus"},
        has_calendar=False),
    "Toulouse": FeedSpec(route_type_modes=None, has_calendar=False),
}


@dataclass
class Feed:
    """
    A city's GTFS already resolved into what the analysis consumes.

    `stops` are the physical stops of the clip; `feeder` and `struct` are the two
    service layers, and a stop can be in both (a point served by both tram and bus
    belongs to both). `departures` is indexed by `stop_id` over the whole window, not
    per day.

    `all_stops` is the raw table, with no filter at all — it exists because the origin
    of Brno's OSM tile grid comes from the bbox of *all* lines, and filtering first
    would shift the origin and orphan the 130 tiles on disk.
    """
    city: str
    all_stops: pd.DataFrame
    stops: pd.DataFrame
    feeder: pd.DataFrame
    struct: pd.DataFrame
    departures: pd.Series
    profile: pd.DataFrame
    window: list[int]
    struct_modes: set
    trips: pd.DataFrame
    calendar: pd.DataFrame | None
    calendar_dates: pd.DataFrame
    # Layer membership by *mode*, over the whole feed and independent of any
    # radius. `within()` reopens the clip from here and not from `feeder`/`struct`:
    # intersecting with the already-clipped set can only shrink, and §6, which
    # sweeps 5 to 20 km, would be stuck with the 10 km stops.
    feeder_ids: pd.Index
    struct_ids: pd.Index
    #: service_ids with at least one active day in the window. Sanity diagnostic:
    #: a feed whose number here collapses changed calendar, not supply.
    n_services: int

    @property
    def n_days(self) -> int:
        return len(self.window)

    def departures_of(self, stops: pd.DataFrame) -> np.ndarray:
        """Departures in the window for each stop of the given table, in the same order."""
        return self.departures.reindex(stops.index).fillna(0).to_numpy()

    def within(self, centre, radius_km, margin_km=1.0) -> "Feed":
        """
        Copy of the feed with stops clipped to `radius_km + margin_km` from the centre.

        The margin is what keeps the edge cell from reading as uncovered because of a
        clipping artefact: it may be served by a stop just outside the clip, and a 1 km
        margin comfortably covers the 500/1000 m walking radius.
        """
        keep = haversine_km(self.all_stops["stop_lat"], self.all_stops["stop_lon"],
                            centre) <= radius_km + margin_km
        stops = self.all_stops[keep]
        stops = stops[stops["location_type"].astype(str) == "0"]
        stops = stops.dropna(subset=["stop_lat", "stop_lon"]).set_index("stop_id")
        return replace(self,
                       stops=stops,
                       feeder=stops.loc[stops.index.intersection(self.feeder_ids)],
                       struct=stops.loc[stops.index.intersection(self.struct_ids)])

    def describe_stops(self, feeder_label="bus", struct_label="tram/trolley") -> str:
        return (f"{len(self.feeder):,} feeder stops ({feeder_label}) | "
                f"{len(self.struct):,} structuring stops ({struct_label})")

    def check_calendar(self) -> str:
        """
        Calendar coherence over the window — the check that runs before anything else.

        This is not ceremony: it is exactly the test that Ostrava's discarded
        aggregate failed (best Wednesday with 586 trips, Sunday above a weekday).
        A feed that fails here supports no metric downstream, because from §3 on
        everything derives from scheduled departures.

        Raises:
            AssertionError: if any day in the window is empty, or if the weekend
                has more service than the weekday.

        Returns:
            str: the diagnostic line, for the notebook to print.
        """
        weekend = self.profile["dow"].isin(["Sat", "Sun"])
        wd = self.profile.loc[~weekend, "trips"].mean()
        we = self.profile.loc[weekend, "trips"].mean()
        assert self.profile["trips"].min() > 0, "empty day in the window — calendar is broken"
        assert we < wd, "weekend outranks weekday — calendar is broken"
        return (f"trips/day: weekday {wd:,.0f} | weekend {we:,.0f} "
                f"({100 * we / wd:.0f}% of weekday)")

    @property
    def weekday_weekend(self) -> tuple[float, float]:
        """Mean trips per weekday and per weekend day."""
        weekend = self.profile["dow"].isin(["Sat", "Sun"])
        return (float(self.profile.loc[~weekend, "trips"].mean()),
                float(self.profile.loc[weekend, "trips"].mean()))


def _read_gtfs(city: str, name: str, columns=None) -> pd.DataFrame:
    """Read one table of the city's GTFS, whether it is `.txt` or `.parquet`."""
    p = paths.city(city)
    if p.gtfs_is_parquet:
        return pd.read_parquet(p.gtfs_static / f"{name}.parquet", columns=columns)
    return pd.read_csv(p.gtfs_static / f"{name}.txt", encoding="utf-8-sig",
                       low_memory=False, usecols=columns)


def load_feed(city: str, struct_modes, *, radius_km: float | None = -1.0,
              margin_km: float = 1.0) -> Feed:
    """
    Load the city's GTFS and resolve the two service layers.

    The feeder / structuring split is the only analysis parameter that enters here,
    and it enters as an argument precisely so it stays visible in the notebook: which
    modes form the high-frequency backbone is a debatable decision — in Brno the
    regional train runs at bus frequency inside the clip and therefore sits in the
    feeder layer.

    Parameters:
        city (str): 'Brno', 'Toulouse' or 'Ostrava'.
        struct_modes (set): mode names considered structuring.
        radius_km (float | None): stop clip; `-1.0` uses the radius declared in
            `loadmodel.study_area`, `None` does not clip.
        margin_km (float): slack beyond the radius, so the edge cell does not read as
            uncovered because of a clipping artefact.

    Returns:
        Feed
    """
    spec = FEEDS[city]
    area = study_area.area(city)
    if radius_km == -1.0:
        radius_km = area.clip_radius_km

    routes = _read_gtfs(city, "routes")
    trips = _read_gtfs(city, "trips")
    all_stops = _read_gtfs(city, "stops")
    stop_times = _read_gtfs(city, "stop_times",
                            columns=["trip_id", "stop_id", "pickup_type"])
    calendar_dates = _read_gtfs(city, "calendar_dates")
    calendar = _read_gtfs(city, "calendar") if spec.has_calendar else None

    if spec.route_type_modes is not None:
        routes = routes.assign(mode=routes["route_type"].map(spec.route_type_modes))

    # mode → trip → stop. `served` is the set of modes that stop at each point.
    trip_mode = trips.merge(routes[["route_id", "mode"]], on="route_id", how="left")
    st_mode = stop_times.merge(trip_mode[["trip_id", "mode"]], on="trip_id", how="left")
    served = st_mode.groupby("stop_id")["mode"].agg(lambda s: set(s.dropna()))

    struct_modes = set(struct_modes)
    struct_ids = served[served.apply(lambda m: bool(m & struct_modes))].index
    feeder_ids = served[served.apply(lambda m: bool(m - struct_modes))].index

    # Scheduled departures in the window. Not "every service flagged Wednesday":
    # `calendar.txt` holds seasonal variants that carry `wednesday == 1` and never
    # run on the same day, so merging them would double the count. `service_days`
    # resolves day by day and returns, per service, on how many of the 21 days it
    # actually runs.
    days = service_days(calendar, calendar_dates)
    sd = st_mode.merge(trips[["trip_id", "service_id"]], on="trip_id", how="left")
    sd = sd[sd["pickup_type"].astype(str) != "1"]        # 1 = no pickup

    feed = Feed(
        city=city,
        all_stops=all_stops,
        stops=all_stops, feeder=all_stops, struct=all_stops,   # replaced below
        departures=departures_in_window(sd, days),
        profile=window_profile(trips, days, calendar, calendar_dates),
        window=window_dates(),
        struct_modes=struct_modes,
        trips=trips, calendar=calendar, calendar_dates=calendar_dates,
        feeder_ids=feeder_ids, struct_ids=struct_ids, n_services=len(days))

    # Both layers are defined on the raw table and only then clipped, so that
    # `within()` can reopen the radius without rereading the feed (§6 sweeps up to
    # 20 km).
    stops = all_stops[all_stops["location_type"].astype(str) == "0"]
    stops = stops.dropna(subset=["stop_lat", "stop_lon"]).set_index("stop_id")
    feed.stops = stops
    feed.feeder = stops.loc[stops.index.intersection(feeder_ids)]
    feed.struct = stops.loc[stops.index.intersection(struct_ids)]

    if radius_km is None:
        return feed
    return feed.within(area.centre, radius_km, margin_km)


# =============================================================================
# Pedestrian network
# =============================================================================

class WalkGraph:
    """
    OpenStreetMap pedestrian graph, projected, anchored to a set of cells.

    The graph keeps the query cells because every question put to it has the form
    "for each cell, what is the distance to the nearest stop" — passing the grid on
    every call would only multiply the chance of passing the wrong one.

    Distance here is always **network** distance, never straight-line: that is the
    difference between a stop across the river and a stop reachable on foot.
    """

    def __init__(self, graph, node_ids, node_x, node_y, projection, cells):
        self.graph = graph
        self.node_ids = node_ids
        self.node_x = node_x
        self.node_y = node_y
        self.projection = projection
        self.cell_x, self.cell_y = projection.xy(cells["lon"].to_numpy(),
                                                 cells["lat"].to_numpy())

    # -- construction ---------------------------------------------------------
    @classmethod
    def build(cls, city: str, cells: pd.DataFrame, *, feed: Feed,
              centre=None, radius_km: float | None = -1.0,
              margin_km: float = 1.0, projection: LocalProjection | None = None,
              verbose: bool = True) -> "WalkGraph":
        """
        Build the graph from the cached OSM tiles that touch the study area.

        Tiles exist only around the stops — a cell can only be covered if it is a few
        hundred metres from one, and network distance is always ≥ straight-line
        distance, so a distant tile changes no number, only start-up time.

        Parameters:
            city (str): city.
            cells (pd.DataFrame): query grid, with `lon` and `lat`.
            feed (Feed): used for the tile grid origin and for the projection.
            centre (tuple | None): clip centre; that of `study_area` if omitted.
            radius_km (float | None): radius; `-1.0` uses that of `study_area`, `None`
                loads every tile on disk.
            margin_km (float): same stop slack as `Feed.within`.
            projection (LocalProjection | None): reuses an existing projection
                — required when two graphs need comparable coordinates
                (§6 compares a wide graph with the clip's).
            verbose (bool): print progress.

        Returns:
            WalkGraph
        """
        area = study_area.area(city)
        centre = centre or area.centre
        if radius_km == -1.0:
            radius_km = area.clip_radius_km

        grid = osm_tiles.resolve(city, feed.all_stops)
        osm_dir = paths.city(city).osm / grid.grid.subdir
        every = grid.tiles(osm_dir)
        if not every:
            raise FileNotFoundError(
                f"no pedestrian tile in {osm_dir} — "
                f"run scripts/acquisition/fetch_osm.py --city {city}")

        if radius_km is None:
            tiles = every
        else:
            # + stop margin + one walking radius of slack
            tiles = grid.tiles_near(osm_dir, centre, radius_km + margin_km + 1.0)
        if verbose:
            print(f"{len(tiles)}/{len(every)} pedestrian tiles kept (study area)")

        projection = projection or LocalProjection.centred_on(
            feed.stops["stop_lat"], feed.stops["stop_lon"])
        graph, coords = _read_walk_tiles(tiles)
        graph = graph.subgraph(max(nx.connected_components(graph), key=len)).copy()

        node_ids = np.fromiter(graph.nodes, dtype=np.int64)
        lats = np.array([coords[n][0] for n in node_ids])
        lons = np.array([coords[n][1] for n in node_ids])
        if verbose:
            print(f"pedestrian graph: {graph.number_of_nodes():,} nodes / "
                  f"{graph.number_of_edges():,} edges (largest component)")

        return cls(graph, node_ids,
                   projection.x(lons).astype(np.float32),
                   projection.y(lats).astype(np.float32),
                   projection, cells)

    # -- queries --------------------------------------------------------------
    def dist_to(self, stops: pd.DataFrame) -> np.ndarray:
        """Network distance, in metres, from each cell to the nearest stop."""
        sx, sy = self.projection.of_stops(stops)
        return net_dist_to_stations(self.cell_x, self.cell_y, sx, sy,
                                    self.node_x, self.node_y, self.node_ids, self.graph)

    def service_within(self, stops: pd.DataFrame, departures, radius_m) -> np.ndarray:
        """
        Departures reachable from each cell: the sum of departures of every stop within
        `radius_m` **along the pedestrian network**.

        This is the quantity the Gini is computed on — the difference between "is there
        a stop nearby?" (coverage) and "how much service reaches it?" (equity).
        """
        sx, sy = self.projection.of_stops(stops)
        return net_accessible_capacity(self.cell_x, self.cell_y, sx, sy,
                                       np.asarray(departures, float),
                                       self.node_x, self.node_y, self.node_ids,
                                       self.graph, radius=radius_m)

    @property
    def size(self) -> tuple[int, int]:
        return self.graph.number_of_nodes(), self.graph.number_of_edges()


def _read_walk_tiles(tiles) -> tuple[nx.Graph, dict]:
    """
    Undirected graph from the Overpass tiles, weighted in metres.

    Ways are deduplicated by OSM id because a way crossing the boundary of two tiles
    appears whole in both — without deduplication the edges are added twice and
    Dijkstra gets slower without changing the result.
    """
    graph = nx.Graph()
    coords: dict[int, tuple[float, float]] = {}
    seen: set[int] = set()
    for tile in tiles:
        for el in json.loads(Path(tile).read_text()).get("elements", []):
            if el.get("type") != "way" or el["id"] in seen:
                continue
            seen.add(el["id"])
            nodes, geometry = el["nodes"], el.get("geometry")
            if not geometry:
                continue
            for k in range(len(nodes) - 1):
                a, b = geometry[k], geometry[k + 1]
                coords[nodes[k]] = (a["lat"], a["lon"])
                coords[nodes[k + 1]] = (b["lat"], b["lon"])
                graph.add_edge(nodes[k], nodes[k + 1],
                               weight=_hav(a["lat"], a["lon"], b["lat"], b["lon"]))
    return graph, coords


# =============================================================================
# Maps
# =============================================================================

def category_map(cells: pd.DataFrame, category, palette: dict, *,
                 projection: LocalProjection, outline: dict,
                 labels: dict | None = None, opacity=0.6, show=None,
                 half_m: float = 500.0, zoom: int = 10) -> folium.Map:
    """
    Folium map with one toggleable layer per cell category.

    The three notebook maps (coverage, classes A–D, LISA clusters) were the same
    code with a different colour dictionary. Here it is a single function; what
    changes between them — categories, colours, labels, which layers start on — is an
    argument.

    Parameters:
        cells (pd.DataFrame): grid, with `lon` and `lat`.
        category: label of each cell (same order as `cells`).
        palette (dict): category → colour. The dictionary **order** is the order of the
            layers in the control.
        projection (LocalProjection): used only for the reference latitude of the
            carreau and to centre the map.
        outline (dict): GeoJSON of the study area outline.
        labels (dict | None): category → legend name; the category name with the cell
            count, if omitted.
        opacity (float | dict): fill opacity, global or per category.
        show (set | None): categories that start visible; all, if omitted.
        half_m (float): half-side of the cell in metres (500 → 1 km grid).
        zoom (int): initial zoom.

    Returns:
        folium.Map
    """
    category = np.asarray(category)
    fmap = folium.Map(location=[projection.lat0, projection.lon0], zoom_start=zoom,
                      tiles="CartoDB positron", prefer_canvas=True)

    for name, colour in palette.items():
        subset = cells[category == name]
        alpha = opacity[name] if isinstance(opacity, dict) else opacity
        label = (labels or {}).get(name, f"{name} ({len(subset):,})")
        group = folium.FeatureGroup(name=label,
                                    show=True if show is None else name in show)
        folium.GeoJson(
            carreaux_geojson(subset, projection.lat0, half_m=half_m),
            style_function=lambda _f, c=colour, a=alpha: {
                "color": None, "weight": 0, "fillColor": c, "fillOpacity": a},
        ).add_to(group)
        group.add_to(fmap)

    folium.GeoJson(outline, name="Study area boundary",
                   style_function=lambda _f: {"color": "#333", "weight": 1.6,
                                              "fill": False}).add_to(fmap)
    folium.LayerControl(collapsed=False).add_to(fmap)
    return fmap


# =============================================================================
# Study-area sensitivity (§6)
# =============================================================================

@dataclass
class SweepResult:
    """Table of metrics per radius, plus the Lorenz curves for the plot."""
    table: pd.DataFrame
    lorenz: dict[float, tuple[np.ndarray, np.ndarray]]
    struct_stops: dict[float, int]


def study_area_sweep(city: str, feed: Feed, *, radii, score_fn, r_feeder: float,
                     r_struct: float, projection: LocalProjection,
                     verbose: bool = True) -> SweepResult:
    """
    Equity and cluster metrics for a series of study-area radii.

    Runs the chain **once** at the largest radius and evaluates nested subsets,
    instead of running the whole pipeline per radius. This is legitimate because a
    cell's accessibility depends only on the stops within ~1 km of it: a cell 7 km
    from the centre has exactly the same value in a 10 km clip and in a 20 km one. The
    exception is the outer ring, where stops are cut at `max(radii) + 1 km` and
    service is slightly underestimated — so the largest-radius row is conservative
    and the inner ones are exact.

    The function never touches the notebook's state: it builds its own graph and its
    own grid, and returns a table. The official clip of the analysis remains the one
    in §0.

    Parameters:
        city (str): city.
        feed (Feed): loaded feed (stops are reopened to the largest radius here).
        radii (list[float]): radii to evaluate, in km, in increasing order.
        score_fn (callable): `(d_feeder, d_struct, service) -> score`, the same MCDA
            score as §4 — passed as a function so that the AHP weights chosen in the
            notebook are the ones actually used here.
        r_feeder, r_struct (float): walking radii in metres.
        projection (LocalProjection): the same projection as §1, so the coordinates
            are comparable.
        verbose (bool): print progress.

    Returns:
        SweepResult
    """
    area = study_area.area(city)
    rmax = float(max(radii))

    cells, _ = load_region_cells(city)
    cells = cells.assign(dist_km=haversine_km(cells["lat"], cells["lon"], area.centre))
    cells = cells[cells["dist_km"] <= rmax].reset_index(drop=True)

    wide = feed.within(area.centre, rmax)
    if verbose:
        print(f"{len(cells):,} cells | {cells.ind.sum():,.0f} inhabitants | "
              f"{len(wide.feeder):,} feeder + {len(wide.struct):,} structuring stops "
              f"(R <= {rmax:.0f} km)")

    graph = WalkGraph.build(city, cells, feed=feed, radius_km=rmax,
                            projection=projection, verbose=verbose)
    cells["d_feeder"] = graph.dist_to(wide.feeder)
    cells["d_struct"] = graph.dist_to(wide.struct)
    cells["acc_service"] = (
        graph.service_within(wide.feeder, wide.departures_of(wide.feeder), r_feeder)
        + graph.service_within(wide.struct, wide.departures_of(wide.struct), r_struct))
    del graph                                    # the wide graph is expensive and no longer needed

    rows, lorenz, struct_stops = [], {}, {}
    for radius in radii:
        inner = cells[cells["dist_km"] <= radius]
        weights = inner["ind"].to_numpy()
        service = inner["acc_service"].to_numpy()
        d_feeder = inner["d_feeder"].to_numpy()
        d_struct = inner["d_struct"].to_numpy()
        xs, ys = lorenz_points(service, weights)

        score = score_fn(d_feeder, d_struct, service)
        gx = np.round(projection.x(inner["lon"].to_numpy()) / 1000).astype(int)
        gy = np.round(projection.y(inner["lat"].to_numpy()) / 1000).astype(int)
        nb, mask, cnt = grid_neighbours(gx, gy)
        moran_i, z, lz, pval = moran_lisa(score, nb, mask, cnt)
        # FDR (BH), not a bare α = 0.05: this is the conclusion of §5.1
        lisa = lisa_quadrants(z, lz, pval, cnt, alpha=bh_threshold(pval, 0.05))

        rows.append({
            "cells": float(len(inner)),
            "pop": float(weights.sum()),
            "Gini": float(gini(service, weights)),
            "bottom 50%": 100 * float(np.interp(0.5, xs, ys)),
            "no stop %": 100 * float(weights[service <= 0].sum() / weights.sum()),
            "covered %": 100 * float(
                weights[(d_feeder <= r_feeder) | (d_struct <= r_struct)].sum()
                / weights.sum()),
            "Moran's I": float(moran_i),
            "HH pop%": 100 * float(weights[lisa == "HH"].sum() / weights.sum()),
            "LL pop%": 100 * float(weights[lisa == "LL"].sum() / weights.sum()),
        })
        lorenz[radius] = (xs, ys)
        struct_stops[radius] = int(
            (haversine_km(wide.struct["stop_lat"], wide.struct["stop_lon"],
                          area.centre) <= radius).sum())

    table = pd.DataFrame(rows, index=[f"R = {r:.0f} km" for r in radii])
    return SweepResult(table=table, lorenz=lorenz, struct_stops=struct_stops)


# =============================================================================
# Output
# =============================================================================

def print_summary(rows, width: int = 24):
    """
    Print the report's block of numbers with aligned labels.

    The point of the block is traceability: every value quoted in
    `docs/secondment_report_accessibility_*.md` comes from a variable of this run,
    not from a manual copy. What made it untouchable was the column width written by
    hand in each f-string — renaming a label meant recounting spaces on thirty lines.
    Here the width is an argument.

    Parameters:
        rows (iterable): `(label, value)` pairs with the value already formatted. A
            `None` value prints only the label, which gives a section header
            (`'COVERAGE'`) or a blank line (`''`). Sub-item indentation goes in the
            label itself.
        width (int): width of the label column.
    """
    for label, value in rows:
        print(label if value is None else f"{label:<{width}} {value}")
