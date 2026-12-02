"""Geometry of each city's OSM tile grid.

The same rectangle lived in two places: `scripts/acquisition/fetch_osm.py`, which
downloads the tiles, and each accessibility notebook, which rebuilds a tile's bbox
from its filename to discard those far from the study area. Two copies of the same
number is how the on-disk cache and the code that reads it drift out of sync
without anyone noticing — and here the symptom would be silent: a tile discarded
by mistake becomes a hole in the pedestrian graph, and the population around it
reads as "no coverage", which is indistinguishable from a legitimate result.

The two naming schemes are **not** unifiable. There are 173 Brno tiles and 109
Toulouse tiles already on disk; renaming either set would break the cache for no
gain. A new city uses `"rowcol"`.

Only the geometry lives here. Paths live in `loadmodel.paths`, the analysed clip
in `loadmodel.study_area`.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DEG_PER_KM_LAT = 1 / 111.320


@dataclass(frozen=True)
class Grid:
    """Tile geometry for a city. `naming` decides the file name."""
    step: float
    naming: str                                    # "rowcol" | "index"
    margin: float = 0.05                           # only for an origin derived from the stops
    pinned: tuple[float, float, float, float] | None = None   # (S, W, N, E)
    subdir: str = "pt"
    barriers: bool = True                          # fetch water-barrier tiles


GRIDS = {
    "Brno": Grid(step=0.10, naming="rowcol"),
    # Ostrava's grid is **pinned**, unlike Brno's. Its feed is assembled, not
    # published, so the set of stops changes when the scope changes (urban
    # operator only vs every operator serving the study area) — and an origin
    # derived from the stops would shift with it, renumbering every tile and
    # orphaning the cache. The origin is Brno's scheme shifted to a round position
    # that covers a 21 km clip in any direction.
    "Ostrava": Grid(step=0.10, naming="rowcol",
                    pinned=(49.4439, 17.8019, 50.0539, 18.7019)),
    # `fetch_toulouse_osm.py` never fetched barriers, and the Toulouse notebook
    # does not read them. Keep False so that running the acquisition script does
    # not drop new files into a folder whose contents the analyses already treat
    # as closed.
    "Toulouse": Grid(step=0.05, naming="index", barriers=False,
                     pinned=(43.3611, 1.1211, 43.7799, 1.7205)),
}


@dataclass(frozen=True)
class ResolvedGrid:
    """Grid with its origin already resolved — can go from file name to bbox.

    The origin of a `pinned` grid is constant; Brno's comes from the stop bbox,
    which is why `resolve` requires the stops table for that city.
    """
    grid: Grid
    south: float
    west: float
    north: float
    east: float

    @property
    def ncol(self) -> int:
        """Grid columns — only meaningful in the `index` scheme (row-major)."""
        return len(np.arange(self.west, self.east, self.grid.step))

    @property
    def nrow(self) -> int:
        return len(np.arange(self.south, self.north, self.grid.step))

    def bbox_of(self, tile: Path) -> tuple[float, float, float, float]:
        """(S, W, N, E) of the tile, read from the file name — without opening the JSON.

        This is what makes discarding distant tiles cheap: the decision comes
        from the name, and the JSON (a few MB each) is only opened for the
        survivors.
        """
        step = self.grid.step
        if self.grid.naming == "index":
            row, col = divmod(int(tile.stem.split("_")[-1]), self.ncol)
        else:
            row, col = (int(p) for p in tile.stem.split("_")[2:4])
        s = self.south + row * step
        w = self.west + col * step
        return s, w, min(s + step, self.north), min(w + step, self.east)

    def tiles(self, osm_dir: Path) -> list[Path]:
        """Pedestrian tiles on disk, in grid order.

        Filters by name format, not just by prefix: the two schemes coexist in
        the repository, and a `walk_tile_3_7.json` read as a row-major index
        would give a bbox anywhere.
        """
        found = [f for f in osm_dir.glob("walk_tile_*.json")
                 if self._matches_naming(f)]
        if self.grid.naming == "index":
            return sorted(found, key=lambda f: int(f.stem.split("_")[-1]))
        return sorted(found)

    def _matches_naming(self, tile: Path) -> bool:
        parts = tile.stem.split("_")[2:]
        if self.grid.naming == "index":
            return len(parts) == 1 and parts[0].isdigit()
        return len(parts) == 2 and all(p.isdigit() for p in parts)

    def tiles_near(self, osm_dir: Path, centre: tuple[float, float],
                   radius_km: float) -> list[Path]:
        """Tiles touching a disc of radius `radius_km` around `centre`.

        The test is overlap with the disc's *bounding box*, not with the disc: a
        corner tile is included without actually being within `radius_km`. This
        is deliberate — the cost of one tile too many is load time, the cost of
        one too few is a hole in the graph.
        """
        lat0, lon0 = centre
        dlat = radius_km * DEG_PER_KM_LAT
        dlon = radius_km * DEG_PER_KM_LAT / np.cos(np.radians(lat0))
        lo_lat, hi_lat = lat0 - dlat, lat0 + dlat
        lo_lon, hi_lon = lon0 - dlon, lon0 + dlon

        keep = []
        for tile in self.tiles(osm_dir):
            s, w, n, e = self.bbox_of(tile)
            if not (n < lo_lat or s > hi_lat or e < lo_lon or w > hi_lon):
                keep.append(tile)
        return keep


def resolve(city: str, stops=None) -> ResolvedGrid:
    """City grid with its origin resolved.

    Parameters:
        city (str): 'Brno', 'Ostrava' or 'Toulouse'.
        stops (pd.DataFrame | None): **unfiltered** `stops.txt` — required for
            cities with a derived origin. Leaving it unfiltered is not an
            oversight: the acquisition script took the origin from the bbox of
            all rows, and filtering by `location_type` before taking the minimum
            would shift the origin and renumber every tile already downloaded.

    Returns:
        ResolvedGrid
    """
    try:
        grid = GRIDS[city]
    except KeyError:
        raise ValueError(
            f"unknown city: {city!r}; expected one of {tuple(GRIDS)}") from None

    if grid.pinned is not None:
        return ResolvedGrid(grid, *grid.pinned)

    if stops is None:
        raise ValueError(
            f"the grid for {city} has an origin derived from the stops: pass `stops`")
    return ResolvedGrid(
        grid,
        south=float(stops["stop_lat"].min()) - grid.margin,
        west=float(stops["stop_lon"].min()) - grid.margin,
        north=float(stops["stop_lat"].max()) + grid.margin,
        east=float(stops["stop_lon"].max()) + grid.margin,
    )
