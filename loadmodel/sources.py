"""External data sources and download destinations — Toulouse (Tisséo), Brno
(IDS JMK) and Ostrava (DPO).

Toulouse and Brno come from stable links published by the operators or by the
national open-data portals (transport.data.gouv.fr in France, data.brno.cz /
KORDIS in Czechia). Ostrava is the exception: there is no open GTFS distribution
from the operator or the coordinator (ODIS), and the feed is assembled from
**two** sources — NeTEx from CIS JŘ (timetables and calendar) and a third-party
aggregate (stop coordinates). See the comment on `OSTRAVA`.

It lives inside the package — not in `scripts/` — so it stays importable after
`scripts/` was organised into subfolders: `from loadmodel.sources import ...`
works from any depth, without touching `sys.path`.

It handles *acquisition* (where the data comes from, where it lands). *Analysis*
paths live in `loadmodel.paths`.

The cities **do not publish the same thing in real time**, and the code does not
pretend they do:

    Toulouse  TripUpdates      -> `arrival_delay` comes ready-made in the feed
    Brno      VehiclePositions -> position + `stop_id` + timestamp; the delay
                                  has to be derived against `stop_times`

`gtfs_rt_kind` carries this difference to whoever collects and whoever
consolidates, instead of leaving it implicit in the file name.
"""
from dataclasses import dataclass
from pathlib import Path

from .paths import DATA

# --- Cidades ----------------------------------------------------------------


@dataclass(frozen=True)
class CitySources:
    """Acquisition sources and destinations for a city.

    On-disk layouts diverge for historical reasons — Toulouse keeps everything
    under `raw/`, Brno has the static GTFS directly in `data/Brno/gtfs_static`
    (that is where `loadmodel.paths.city("Brno")` reads from). Instead of
    renaming folders and breaking the existing analysis, each city declares where
    its things actually live.
    """
    name: str
    root: Path
    tz: str                            # local time zone — defines the day boundary in consolidation
    operator: str                      # who publishes the feed; prefix of saved files
    gtfs_static_dir: Path              # unzipped static GTFS (.txt)
    gtfs_static_url: str
    gtfs_static_refresh: str           # republication cadence, for scheduling
    # "zip" (one package) | "loose" (loose files) | "netex" (NeTEx + conversion)
    gtfs_static_kind: str = "zip"
    gtfs_static_files: tuple[str, ...] | None = None   # only for "loose"/"netex"
    gtfs_static_agency: str | None = None              # agency_id to clip from the feed
    operator_legal_name: str | None = None             # how the operator names itself in the NeTEx
    netex_urls: tuple[str, ...] = ()                   # NeTEx publications to download
    _aggregate_dirname: str | None = None              # destination of the raw aggregate feed
    gtfs_rt_url: str | None = None
    gtfs_rt_kind: str | None = None    # "trip_updates" | "vehicle_positions"
    gtfs_rt_alerts_url: str | None = None
    bikeshare_gbfs: str | None = None
    _bikeshare_dirname: str | None = None

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def gtfs_rt_dir(self) -> Path:
        """Raw snapshots of the real-time feed (one parquet per tick)."""
        return self.raw / "gtfs_rt"

    @property
    def rt_daily_dir(self) -> Path:
        """One consolidated parquet per completed local day."""
        return self.root / "gtfs_rt_daily"

    @property
    def alerts_dir(self) -> Path:
        """Service-alert snapshots (only when the content changes)."""
        return self.raw / "gtfs_rt_alerts"

    @property
    def alerts_in_rt_feed(self) -> bool:
        """Do the alerts come in the same feed as positions/delays?

        In Brno yes (a single `.dat` with VehiclePositions + Alerts); in Toulouse
        they are separate endpoints. The collector needs to know so as not to make
        two requests where one is enough.
        """
        return self.gtfs_rt_alerts_url == self.gtfs_rt_url

    @property
    def archive_dir(self) -> Path:
        """Distinct versions of the static GTFS, deduplicated by hash."""
        return self.raw / "gtfs_archive"

    @property
    def bikeshare_dir(self) -> Path | None:
        if self._bikeshare_dirname is None:
            return None
        return self.raw / self._bikeshare_dirname

    @property
    def aggregate_dir(self) -> Path | None:
        """Raw aggregate feed, before clipping to the city.

        Only exists where the city has no feed of its own and the data comes from
        a package covering many agencies. In Ostrava it serves only as a source
        of coordinates for `scripts/processing/netex_to_gtfs.py`.
        """
        if self._aggregate_dirname is None:
            return None
        return self.raw / self._aggregate_dirname

    @property
    def netex_dir(self) -> Path:
        """Raw NeTEx publications, before conversion to GTFS."""
        return self.raw / "netex"

    @property
    def processed(self) -> Path:
        return self.root / "processed"

    @property
    def rt_prefix(self) -> str:
        """Prefix of snapshot files — reflects what the feed actually carries.

        Calling a file full of vehicle positions `trip_updates_` would confuse
        consolidation and analysis months later.
        """
        return f"{self.gtfs_rt_kind}_"

    def ensure(self) -> "CitySources":
        """Create this city's write directories.

        Explicit, and not at module import: importing `sources` to read a URL
        must not create another city's folder tree as a side effect — on the
        server that scatters empty directories on every run.
        """
        dirs = [self.gtfs_static_dir, self.archive_dir, self.processed]
        # Without a real-time feed there is nothing to consolidate: creating
        # `gtfs_rt/`, `gtfs_rt_daily/` and `gtfs_rt_alerts/` for Ostrava would only
        # leave three permanently empty folders suggesting a collection that
        # does not exist.
        if self.gtfs_rt_url is not None:
            dirs += [self.gtfs_rt_dir, self.rt_daily_dir, self.alerts_dir]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
        for opt in (self.bikeshare_dir, self.aggregate_dir):
            if opt is not None:
                opt.mkdir(parents=True, exist_ok=True)
        return self


TOULOUSE = CitySources(
    name="Toulouse",
    root=DATA / "Toulouse",
    tz="Europe/Paris",
    operator="Tisseo",
    gtfs_static_dir=DATA / "Toulouse" / "raw" / "gtfs_static",
    # Tisséo — official operator (metro / tram / bus / cable car)
    gtfs_static_url="https://www.data.gouv.fr/api/1/datasets/r/64318177-f5b5-4144-a6be-2d0f22d26c77",
    gtfs_static_refresh="daily at 04:15 (Europe/Paris), rolling window of ~5 weeks",
    gtfs_rt_url="https://api.tisseo.fr/opendata/gtfsrt/GtfsRt.pb",
    gtfs_rt_kind="trip_updates",
    gtfs_rt_alerts_url="https://api.tisseo.fr/opendata/gtfsrt/Alert.pb",
    # VélôToulouse — shared bikes (GBFS), demand / flow proxy
    bikeshare_gbfs="https://api.cyclocity.fr/contracts/toulouse/gbfs/gbfs.json",
    _bikeshare_dirname="velotoulouse",
)

BRNO = CitySources(
    name="Brno",
    root=DATA / "Brno",
    tz="Europe/Prague",
    operator="IDSJMK",
    # No `raw/`: this is where the Brno analysis already reads (see loadmodel.paths.city).
    gtfs_static_dir=DATA / "Brno" / "gtfs_static",
    # KORDIS JMK — primary source cited by the data.brno.cz portal
    gtfs_static_url="https://kordis-jmk.cz/gtfs/gtfs.zip",
    gtfs_static_refresh="weekly, Sunday at 12:00 (Europe/Prague), validity of ~5 months",
    # A single feed with VehiclePositions + Alerts; there are no TripUpdates. The
    # alerts URL is the same on purpose — see `alerts_in_rt_feed`.
    gtfs_rt_url="https://kordis-jmk.cz/gtfs/gtfsReal.dat",
    gtfs_rt_kind="vehicle_positions",
    gtfs_rt_alerts_url="https://kordis-jmk.cz/gtfs/gtfsReal.dat",
)

# WARNING — Ostrava is registered, but no single available feed supports the
# Ostrava analysis. It comes from TWO sources, because neither is enough alone:
#
#   timetables + calendar   ->  NeTEx from CIS JŘ (national authority for jízdní řády)
#   stop coordinates        ->  third-party CZ aggregate
#
# Why not just one:
#
#   * neither DPO nor KODIS/ODIS publishes open GTFS (kodis.cz, api.dpo.cz and
#     dashboard.dpo.cz return 404; opendata.ostrava.cz has no transport dataset;
#     the Mobility Database has no entry for Ostrava);
#   * in the third-party aggregate the DPO calendar is unusable: it only runs from
#     20260126 to 20260330, 46% of trips have no active date at all, the best
#     Wednesday has 586 trips (a real weekday has ~8,000) and Sunday shows MORE
#     service than a weekday. Its *geometry*, however, is correct;
#   * the CIS JŘ NeTEx has the right calendar — `ValidDayBits` marks the exact days
#     and respects holidays (5–6/07/2026 zeroed) — but `<Location/>` is empty in
#     every file: there is not a single coordinate in the publication.
#
# `scripts/processing/netex_to_gtfs.py` joins the two: timetables from the NeTEx,
# positions by stop name from the aggregate (562 of 563 stops resolved).
OSTRAVA = CitySources(
    name="Ostrava",
    root=DATA / "Ostrava",
    tz="Europe/Prague",
    operator="DPO",
    operator_legal_name="Dopravní podnik Ostrava a.s.",
    # Same layout as Brno: `.txt` directly in gtfs_static, no parquet step.
    gtfs_static_dir=DATA / "Ostrava" / "gtfs_static",
    gtfs_static_kind="netex",
    # DrahyMestske = tram + trolleybus (the structuring layer);
    # VerejnaLinkovaDoprava = bus (the feeder layer). Both are needed.
    netex_urls=(
        "https://portal.cisjr.cz/pub/netex/NeTEx_DrahyMestske.zip",
        "https://portal.cisjr.cz/pub/netex/NeTEx_VerejnaLinkovaDoprava.zip",
    ),
    # Source of the coordinates only. `data/merged/` and NOT `data/mhd/`: the mhd
    # subset drops DPO's 12 trolleybus lines (it only carries route_type 0 and 3).
    gtfs_static_url=("https://raw.githubusercontent.com/tangero/"
                     "jizdni-rady-czech-republic/main/data/merged/"),
    gtfs_static_files=("agency.txt", "routes.txt", "stops.txt"),
    gtfs_static_agency="AG_201",       # Dopravní podnik Ostrava a.s.
    _aggregate_dirname="cz_national",
    gtfs_static_refresh="NeTEx republished weekly by CIS JŘ",
    # DPO exposes vehicle positions at dashboard.dpo.cz, but with no documented
    # GTFS-RT endpoint: Ostrava is left out of real-time collection.
)

CITIES = {"Toulouse": TOULOUSE, "Brno": BRNO, "Ostrava": OSTRAVA}


def city(name: str) -> CitySources:
    """Sources for the given city ('Toulouse', 'Brno' or 'Ostrava')."""
    try:
        return CITIES[name]
    except KeyError:
        raise ValueError(
            f"unknown city: {name!r}; expected one of {tuple(CITIES)}") from None


# --- Compatibility: Toulouse names at module level ---------------------------
# Scripts that predate the second city import `config.RAW`, `config.VELO_DIR`
# etc. Kept as Toulouse aliases so the whole pipeline need not be rewritten at
# once; new code should use `sources.city(...)`.
CITY = TOULOUSE.root
RAW = TOULOUSE.raw
GTFS_STATIC_DIR = TOULOUSE.gtfs_static_dir
GTFS_RT_DIR = TOULOUSE.gtfs_rt_dir
RT_DAILY_DIR = TOULOUSE.rt_daily_dir
VELO_DIR = TOULOUSE.bikeshare_dir
PROCESSED = TOULOUSE.processed

TISSEO_GTFS_STATIC = TOULOUSE.gtfs_static_url
TISSEO_GTFS_RT_TRIP_UPDATES = TOULOUSE.gtfs_rt_url
TISSEO_GTFS_RT_ALERTS = TOULOUSE.gtfs_rt_alerts_url
VELOTOULOUSE_GBFS = TOULOUSE.bikeshare_gbfs
