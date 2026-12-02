"""Project path resolution.

Replaces the `sys.path.insert(0, '../src')` calls and hand-written relative
paths in the notebooks, which depend on the working directory and had already
diverged from one another. With the editable install, `ROOT` is resolved from
the location of the package itself and works from anywhere.

Not to be confused with `scripts/config.py`, which handles *acquisition* (source
URLs, download destinations). This module handles *analysis* paths.
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESULTS = ROOT / "results"
DOCS = ROOT / "docs"

CITIES = ("Toulouse", "Brno", "Ostrava")


@dataclass(frozen=True)
class CityPaths:
    """Paths for one city.

    The datasets do not share the same layout — Toulouse went through a
    preprocessing pipeline that produced parquet in `processed/`, while Brno has
    the raw GTFS as `.txt`. Instead of faking symmetry, `gtfs_static` points to
    where the tables actually are in each city, and `gtfs_is_parquet` says in
    which format, for whoever reads them.
    """
    name: str
    root: Path
    pop: Path
    processed: Path
    gtfs_static: Path
    gtfs_is_parquet: bool
    osm: Path
    pop_grid: Path          # this city's 1 km grid (Eurostat census 2021)

    def ensure(self) -> "CityPaths":
        """Create the output directories (not the input ones)."""
        self.processed.mkdir(parents=True, exist_ok=True)
        return self


# On-disk layout per city. Explicit rather than `if Toulouse / else <Brno>`: with
# the else, any new city silently inherited Brno's layout — right by accident for
# Ostrava, wrong for the next one. Here a missing city fails loudly.
_LAYOUT = {
    # gtfs_static, gtfs_is_parquet, osm  (relative to data/<city>/)
    "Toulouse": (("processed",), True, ("raw", "osm")),   # parquet from build_static_tables
    "Brno": (("gtfs_static",), False, ("osm",)),          # .txt from the IDS JMK feed
    "Ostrava": (("gtfs_static",), False, ("osm",)),        # .txt clipped from the CZ aggregate
}


def city(name: str) -> CityPaths:
    """Paths for the given city ('Toulouse', 'Brno' or 'Ostrava')."""
    if name not in CITIES:
        raise ValueError(f"unknown city: {name!r}; expected one of {CITIES}")

    root = DATA / name
    gtfs_parts, is_parquet, osm_parts = _LAYOUT[name]
    return CityPaths(
        name=name,
        root=root,
        pop=root / "pop",
        processed=root / "processed",
        gtfs_static=root.joinpath(*gtfs_parts),
        gtfs_is_parquet=is_parquet,
        osm=root.joinpath(*osm_parts),
        pop_grid=root / "pop" / f"pop_1km_{name.lower()}.parquet",
    )


def results_dir(day: date | None = None) -> Path:
    """Results directory for the day, following the `results/YYYY-MM-DD/` convention."""
    d = day or date.today()
    out = RESULTS / d.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    return out
