"""Study-area geometry for each city.

The accessibility notebooks carried these numbers embedded cell by cell — NUTS
code, clip centre, radius, population-grid bbox — and the same bbox reappeared
inside the scripts that build the data. Two copies of the same number in
different places is how a city's clip and the grid it consumes drift out of sync
without anyone noticing.

Only the *spatial* constants live here. Paths live in `loadmodel.paths`, source
URLs in `loadmodel.sources`.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class StudyArea:
    """Spatial clip of a city.

    `bbox` is the extraction rectangle for the Eurostat 1 km grid and the GTFS
    sub-feed — deliberately loose relative to `clip_radius_km`, so the notebook
    can widen the clip (the sensitivity analysis goes up to 20 km) without
    rebuilding data. `centre` + `clip_radius_km` are the clip actually analysed.
    """
    nuts_l3: str                       # NUTS level-3 code of the region
    region_label: str                  # label for map and chart titles
    centre: tuple[float, float]        # (lat, lon) of the clip centre
    clip_radius_km: float
    bbox: tuple[float, float, float, float]   # (S, W, N, E) in degrees


AREAS = {
    "Toulouse": StudyArea(
        nuts_l3="FRJ23",
        region_label="Haute-Garonne (NUTS FRJ23)",
        centre=(43.6045, 1.4442),      # Capitole
        clip_radius_km=10.0,
        bbox=(42.4, 0.1, 44.2, 2.4),
    ),
    "Brno": StudyArea(
        nuts_l3="CZ064",
        region_label="Jihomoravský kraj (NUTS CZ064)",
        centre=(49.195, 16.608),       # náměstí Svobody
        clip_radius_km=10.0,
        # Reconstructed from the extent of `pop_1km_brno.parquet`: that grid was
        # generated before a script existed, and the original bbox was not recorded.
        # Regenerating it with this bbox does not return the historical file byte
        # for byte.
        bbox=(48.6, 15.4, 49.75, 17.75),
    ),
    "Ostrava": StudyArea(
        nuts_l3="CZ080",
        region_label="Moravskoslezský kraj (NUTS CZ080)",
        # Masarykovo náměstí. Ostrava is polycentric (Poruba ~8 km to the west,
        # Zábřeh, Vítkovice), so "the centre" is a choice, not a fact — it
        # affects the per-class distance-to-centre reading in the LISA analysis.
        centre=(49.8355, 18.2925),
        clip_radius_km=10.0,
        bbox=(49.2, 16.8, 50.4, 19.0),
    ),
}


def area(name: str) -> StudyArea:
    """Study area for the given city."""
    try:
        return AREAS[name]
    except KeyError:
        raise ValueError(
            f"unknown city: {name!r}; expected one of {tuple(AREAS)}") from None
