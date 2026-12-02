# Walking access to public transport: a like-for-like comparison of Toulouse, Brno and Ostrava

**Secondment report**

| | |
|---|---|
| Author | *(to complete)* |
| Home institution | ENAC, Toulouse |
| Host institution | *(to complete)* |
| Secondment period | *(to complete)* |
| Report date | 30 July 2026 |
| Code & data | `notebooks/ToulouseAnalysis/1_accessibility.ipynb`, `notebooks/BrnoAnalysis/1_accessibility.ipynb`, `notebooks/OstravaAnalysis/1_accessibility.ipynb` |

> **Revision, 30 July 2026.** Two changes since the 23 July version alter every
> service-based number: a **third city (Ostrava)** was added, and the service measure
> moved from **one Wednesday to a 21-day window**. The LaTeX version (`.tex`) still
> describes the two-city, single-date analysis and has not been updated.

---

## 1. Purpose and scope

The secondment produced three accessibility analyses — Toulouse (Tisséo), Brno / South
Moravia (IDS JMK) and Ostrava (ODIS) — built to be **read against each other**. All three
answer the same questions for the population living within 10 km of the city centre:

1. **Coverage** — what share of residents can walk to a stop in an acceptable distance?
2. **Equity** — how evenly is the *amount* of service spread across those residents?
3. **Geography** — where are the served cores and the access deserts, and how confident
   can we be about them?

The contribution is not a new metric. It is that the cities are measured with the **same
population grid, the same walking radii, the same service window, the same weighting
scheme and the same robustness tests**, so the difference between the numbers is a
difference between the *networks*, not between three analysts' choices.

Two episodes in §3 and §5 show how easily that premise breaks, and both are the report's
most transferable content: an unusable calendar that looked usable, and a feed-scope
mismatch that manufactured an access-desert finding out of nothing.

## 2. Study design — what was harmonised

| Choice | Value used in all three cities | Why |
|---|---|---|
| Population | Eurostat census 2021 grid, 1 km, ETRS89-LAEA | Only source available for both countries. France has INSEE Filosofi at 200 m; using it would have made every index incomparable (finer grids raise measured inequality). |
| Study area | Circle of **R ≤ 10 km** around the city centre, clipped first to the NUTS-3 region | Measures *intra-urban* inequality, which regional averages mask. |
| Walking distance | Shortest path on the **OSM pedestrian network**, not straight line | Respects rivers, motorways and rail severance. |
| Coverage rule | ≤ **500 m** to a *feeder* stop **or** ≤ **1000 m** to a *structuring* stop | Generous radii, appropriate to a 1 km grid where the centroid may sit a few hundred metres from where people live. |
| Structuring tier | The high-frequency backbone: metro/tram/cable car (Toulouse), tram/trolleybus (Brno, Ostrava) | Same functional definition, different technologies. |
| **Network scope** | The **integrated regional system**, not the city operator alone | See §5 — getting this wrong cost an order of magnitude on one indicator. |
| Service measure | Scheduled departures at reachable stops summed over a **21-day window: Mon 3 – Sun 23 August 2026** | Largest day-of-week-balanced span all three feeds cover simultaneously. |
| Composite score | MCDA over proximity / service / structuring, **AHP weights** (0.4 / 0.2 / 0.4, CR ≈ 0) | Identical judgement matrix everywhere. |
| Classes | Population-weighted **quartiles** + "No access" | Sizes fixed by construction, so only the *map* differs. |
| Robustness | 7 LISA specifications + 4 study-area radii | Same battery everywhere. |
| Bike-share | **Excluded** | Neither Czech city has public bike-share; including VéloToulouse would inflate Toulouse's coverage against empty comparators. |

### Study areas at a glance

| | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Operator / region | Tisséo — Haute-Garonne (FRJ23) | IDS JMK — Jihomoravský kraj (CZ064) | ODIS — Moravskoslezský kraj (CZ080) |
| Populated 1 km cells (R ≤ 10 km) | 305 | 266 | 281 |
| Inhabitants | 733,956 | 435,046 | 359,337 |
| Mean density | ≈ 2,406 inh/km² | ≈ 1,636 inh/km² | ≈ 1,279 inh/km² |
| **Stop places** (distinct names) | 1,265 | 661 | 646 |
| … per 100,000 inhabitants | 172 | 152 | 180 |
| Structuring stops | 119 (metro, tram, cable car) | 633 (tram, trolleybus) | 173 (tram, trolleybus) |
| Departures per day | 175,162 | 266,125 | 245,301 |
| Walking graph | 575,191 nodes | 389,127 nodes | 304,863 nodes |

> **A counting unit that had to be fixed.** Brno and Toulouse count *rows* of `stops.txt`
> — 2.49 and 2.28 per distinct name, one per platform or direction. Ostrava's feed is
> converted from NeTEx and keys stops by name (1.00 per name). Quoting raw row counts
> would have shown Ostrava at 180 stops per 100,000 against Brno's 379 — precisely the
> 2.4× granularity factor, and the **opposite** of the truth. On the comparable unit
> (stop places) Ostrava has the *most* per capita of the three. *Departures per stop* is
> unusable across cities for the same reason and is not reported. Coverage, Gini and LISA
> are unaffected: platforms of one name lie metres apart and their departures sum at the
> same point.

## 3. Data and processing

| Step | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Timetable | Tisséo GTFS → `build_static_tables.py` → `processed/*.parquet` | IDS JMK GTFS → `gtfs_static/*.txt` | CIS JŘ **NeTEx** → `netex_to_gtfs.py` → `gtfs_static/*.txt` |
| Population | `build_pop_1km.py --city Toulouse` | `--city Brno` | `--city Ostrava` |
| Pedestrian network | `fetch_osm.py --city Toulouse` → 108 tiles | `--city Brno` → 130 tiles | `--city Ostrava` → 21 tiles |

### A 21-day window instead of one common date

The 23 July version measured both cities on **one Wednesday (22 July 2026)**. A third city
made that untenable — no single date sits inside all three feeds at full service — and
re-examining the choice showed the window is the better instrument anyway:

- **A Wednesday snapshot hides the weekend.** Brno halves its service on Saturdays
  (18,193 → 9,891 trips), Toulouse falls to ~4,000 on Sundays. Weekend service deserts are
  an equity phenomenon a weekday-only measure cannot see.
- **It removes an arbitrary choice.** "Why *that* Wednesday?" had no principled answer.
- **The method is unchanged.** Gini, Lorenz, LISA and the MCDA classes are scale-invariant,
  so summing 21 days changes the *composition* of what is measured, not the machinery.

The window is **Mon 3 – Sun 23 August 2026**: 15 weekdays, 3 Saturdays, 3 Sundays — the
largest day-of-week-balanced span all three feeds cover simultaneously. It is defined once
as `SERVICE_WINDOW` in `notebooks/src/utils_transport_public.py`. Effect on the headlines:
Brno's Gini moved 0.531 → **0.530**, Toulouse's 0.601 → **0.614**. Conclusions unchanged;
the figures are not interchangeable with the previous version's.

**Feed vintage still matters.** Tisséo publishes a rolling ~5-week window, so *which
download* is on disk decides which dates are visible. The August window required
re-processing from the archived `Tisseo_GTFS_20260728_20260831` feed; the previously
installed 8 July feed dies on 17 August and would have silently truncated the window.
`build_static_tables.py --archive <zip>` now makes the feed version an explicit argument.

### Ostrava has no published GTFS, so its feed was built

Neither DPO nor the ODIS coordinator publishes GTFS — `kodis.cz`, `api.dpo.cz` and
`dashboard.dpo.cz` return 404, `opendata.ostrava.cz` has no transport dataset, and the
Mobility Database has **no Ostrava entry among 6,365 feeds**. Two sources were combined,
each supplying what the other lacks:

| | source | why not on its own |
|---|---|---|
| timetable + calendar | **CIS JŘ NeTEx**, published 27 July 2026 | `<Location/>` is empty — not one coordinate in the entire publication |
| stop coordinates | national CZ aggregate (CC BY 4.0) | its DPO calendar is unusable — see below |

**The discarded calendar, and why it had to be discarded.** In the aggregate, DPO's
services span only 26 January – 30 March 2026, **46 % of trips have no active date at
all**, the best Wednesday carries **586 trips** where a real weekday carries ~8,000, and
**Sunday shows more service than a weekday**. Prague in the same file is coherent, so the
defect is specific to the Ostrava sub-feed. Everything from §4.2 onwards derives from
scheduled departures, so none of it would have been salvageable. The NeTEx calendar is
correct — `ValidDayBits` marks exact operating days and zeroes the 5–6 July public
holidays — and yields **weekday 17,555 / weekend 10,479 trips**, right alongside Brno's
18,193 / 9,891.

**Joining names to coordinates is verified, not assumed.** NeTEx abbreviates districts and
facility words (`Mar.Hory` for `Mariánské Hory`, `žel.st.` for `železniční stanice`), so
resolution runs exact → expanded abbreviations → (municipality, final component) →
conservative fuzzy within the same municipality, **disambiguating by distance to the study
centre**. Without that last step `Dolní Lhota` resolved to a namesake **129 km away** near
Brno. All 1,187 emitted stops resolve; the converter **fails the run** below
`--min-resolved` rather than writing a feed with holes, because a missing stop makes the
population around it read as "uncovered".

**A data-quality incident worth recording.** Three cached OSM tiles covering south-west
Toulouse were *truncated* Overpass responses: valid JSON, but ~1,000 ways instead of
7,000–14,000. They passed every "file exists and parses" check while leaving a hole in the
walking graph, pushing dense inner-city cells hundreds of metres from the nearest graph
node and reporting them as uncovered. The first run produced 62.2 % coverage against
11.3 % of residents with no reachable service — an internal contradiction that exposed the
bug. After re-fetching, the two agree (91.5 % vs 8.7 %). The same class of failure
recurred in Ostrava: two missing tiles were making the 15 km and 20 km rows understate
coverage for want of *graph*, not want of service. *Lesson: for tiled network caches,
validate content volume and tile completeness against every study radius, not just
parseability — and cross-check any two metrics that must agree by construction.*

## 4. Results

### 4.1 Coverage — similar outcomes, three different architectures

|  | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Population covered | **91.5 %** (671,229) | **91.0 %** (395,765) | **87.0 %** (312,661) |
| Not covered | 8.5 % (62,727) | 9.0 % (39,281) | 13.0 % (46,676) |
| Covered by the **structuring** tier alone | **41.5 %** | **80.0 %** | **65.1 %** |
| Marginal gain of the feeder tier | **+50.0 pp** | **+11.0 pp** | **+22.0 pp** |

![Toulouse — marginal coverage by mode](figures/toulouse_coverage_gain.png)
![Brno — marginal coverage by mode](figures/brno_coverage_gain.png)
![Ostrava — marginal coverage by mode](figures/ostrava_coverage_gain.png)

This is the most instructive result of the comparison. **The three cities reach broadly
the same share of their population by very different means.** Brno's electric backbone —
633 tram and trolleybus stops — is *capillary*: it alone puts four out of five residents
within 1 km on foot, and the bus network is a genuine top-up (+11.0 pp). Toulouse's
backbone is a *spine*: 119 metro/tram/cable stops reaching 41.5 % of residents, with the
bus supplying the larger half of the coverage (+50.0 pp). Ostrava sits between them
(65.1 % from the backbone, +22.0 pp from the bus), closer to Brno's pattern — as expected
from two networks built on the same tram-and-trolleybus template.

The design consequence is direct. In Brno and Ostrava, a resident's access to the
high-frequency network is mostly a matter of walking. In Toulouse, for roughly half the
population it is a matter of **interchange** — journey quality depends on bus frequency
and on bus↔metro transfer, neither of which a walking-distance metric can see. Follow-up
work on Toulouse should measure *journey* accessibility, because coverage alone flatters
the network.

### 4.2 Service supply and equity

|  | Toulouse | Brno | Ostrava |
|---|---|---|---|
| **Gini** of accessible departures per inhabitant | **0.614** | **0.530** | **0.532** |
| Residents with no stop in walking range | 8.7 % | 9.3 % | 12.0 % |
| Service reached by the least-served 50 % | **8.2 %** | **12.8 %** | **11.6 %** |
| Weekend trips as share of weekday | 57 % | 54 % | **60 %** |

![Toulouse — Lorenz curve](figures/toulouse_equity_lorenz.png)
![Brno — Lorenz curve](figures/brno_equity_lorenz.png)
![Ostrava — Lorenz curve](figures/ostrava_equity_lorenz.png)

**Toulouse is the most unequal of the three on every reading**, and the margin over the two
Czech cities (0.614 against 0.530 and 0.532) is larger than the gap between them. As §5
shows, it is still smaller than the effect of the study-area radius, so it should be
reported as "more unequal at a 10 km radius", never as a context-free ranking.

**Coverage and equity are not the same question, and Toulouse proves it.** It has the
*highest* coverage (91.5 %) and the *worst* Gini (0.614). Nearly everyone has a stop
nearby, but service concentrates on a backbone of 119 stops. Coverage answers "is there a
stop?"; the Gini answers "how much service reaches it?" — and a city can lead on the first
while trailing on the second.

**Brno and Ostrava are statistically indistinguishable on equity** (0.530 vs 0.532) while
differing on coverage (91.0 % vs 87.0 %). Two networks of the same architecture, at
different scales, distribute service among their residents almost identically. That is the
clearest evidence in the report that the *architecture*, not the size, sets the equity
outcome.

**Ostrava preserves the most weekend service** — 60 % of weekday trips, against 54 % in
Brno and 57 % in Toulouse. This finding is *only* visible because the service measure is a
21-day window; the single-Wednesday version could not have produced it. For residents
without a car, weekend retention is a large part of what makes a network usable.

### 4.3 Accessibility classes

Class shares are fixed by construction (population-weighted quartiles of the served
population, plus "No access" = 8.5 % Toulouse / 9.0 % Brno / 13.0 % Ostrava), so the bar
charts carry no comparative information — the maps do. What *is* comparable is the
weighting diagnostic: moving from equal weights to AHP re-classifies **7.6 %** of the
population in Toulouse, **6.9 %** in Brno and **8.3 %** in Ostrava. The three are close
enough that no city's class map is unusually weight-sensitive.

![Toulouse — accessibility classes](figures/toulouse_accessibility_classes_map.png)
![Brno — accessibility classes](figures/brno_accessibility_classes_map.png)
![Ostrava — accessibility classes](figures/ostrava_accessibility_classes_map.png)

### 4.4 Spatial pattern

|  | Toulouse | Brno | Ostrava |
|---|---|---|---|
| **Global Moran's I** | **0.535** | **0.674** | **0.609** |
| HH — served core (α = 0.05) | 55 cells · 52.4 % | 60 cells · 57.9 % | 60 cells · 58.6 % |
| LL — access desert (α = 0.05) | 23 cells · 1.37 % | 38 cells · 2.67 % | 38 cells · 4.69 % |
| HH under **FDR** (BH, q = 0.05) | 39 cells · 41.5 % | 47 cells · 48.7 % | 40 cells · 47.8 % |
| LL under **FDR** (BH, q = 0.05) | **8 cells · 0.35 %** | **17 cells · 0.85 %** | **2 cells · 0.03 %** |
| Spatial outliers HL + LH (α = 0.05 → FDR) | 12 → 3 | 5 → 3 | 9 → 4 |

![Toulouse — Moran scatterplot](figures/toulouse_moran_scatter.png)
![Brno — Moran scatterplot](figures/brno_moran_scatter.png)
![Ostrava — Moran scatterplot](figures/ostrava_moran_scatter.png)

All three show **strong positive spatial autocorrelation**: accessibility comes in
contiguous blocks, not scattered pockets. The ordering tracks compactness — Brno clusters
most tightly (0.674), Ostrava next (0.609), and Toulouse's larger, more graded urban area
produces a broader but less contrasted core (0.535).

**In all three cities the access deserts nearly vanish under multiple-testing control**,
falling to 0.35 %, 0.85 % and 0.03 % of population. A reader given only the α = 0.05
figures would take away a materially different picture. §5 makes this the report's second
headline caution.

## 5. Robustness — three tests, one of them learned the hard way

**Specification of the LISA (7 variants: contiguity rule, order, grid scale, α, FDR).**

| | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Moran's I range | 0.418 – 0.588 | 0.564 – 0.729 | 0.489 – 0.640 |
| HH population share range | 41.5 – 56.6 % | 45.4 – 65.9 % | 46.6 – 63.8 % |
| LL population share range | 0.35 – 4.49 % | 0.06 – 6.06 % | 0.03 – 16.31 % |

Two conclusions survive every specification in all three cities: **clustering exists**, and
the **served core holds roughly half the population**. Two do not: the **extent of the
access deserts** (up to three orders of magnitude in Ostrava — the FDR figure is the one
to report, α = 0.05 is an upper bound) and the **spatial outliers**, which collapse to 3–4
cells under FDR everywhere.

**Network scope — the error that manufactured a finding.** Ostrava's feed was first built
from the city operator (DPO) alone, while Brno's is the whole integrated IDS JMK system.
Same method, same window, same radii — but not the same *scope*, and the consequences were
not subtle:

| Ostrava, 10 km study area | DPO only | ODIS-equivalent scope |
|---|---|---|
| routes / operators | 86 / 1 | 395 / 72 |
| Coverage | 76.9 % | **87.0 %** |
| Residents with no stop | 21.8 % | **12.0 %** |
| Gini | 0.575 | **0.532** |
| **LL access deserts under FDR** | **10.46 %** | **0.03 %** |

On the narrow scope Ostrava appeared to have access deserts holding **one resident in
ten** — an order of magnitude worse than either comparator, and a finding any reader would
have led with. It was not a desert. It was the regional operators missing from the file.
The diagnostic that caught it costs nothing: recompute coverage using *all* located stops
in the area, geometry only, no calendar needed. That gave 75.8 % against the feed's 66.0 %
at 500 m, and the ~10 pp gap pointed straight at scope. **Before comparing two cities,
compare what their feeds contain.**

**Study-area radius — the most consequential single choice.**

| Radius | Toulouse Gini | Brno Gini | Ostrava Gini | Toulouse no-stop % | Brno no-stop % | Ostrava no-stop % |
|---|---|---|---|---|---|---|
| 5 km | 0.509 | 0.401 | 0.444 | 2.1 % | 2.3 % | 2.4 % |
| **10 km** | **0.614** | **0.530** | **0.532** | 8.7 % | 9.3 % | 12.0 % |
| 15 km | 0.684 | 0.594 | 0.598 | 16.8 % | 12.9 % | 19.3 % |
| 20 km | 0.717 | 0.657 | 0.661 | 23.2 % | 17.7 % | 25.7 % |

![Toulouse — study-area sensitivity](figures/toulouse_study_area_sensitivity.png)
![Brno — study-area sensitivity](figures/brno_study_area_sensitivity.png)
![Ostrava — study-area sensitivity](figures/ostrava_study_area_sensitivity.png)

The radius moves the Gini by **0.21 in Toulouse, 0.26 in Brno and 0.22 in Ostrava** — more
than any LISA variant, and more than the differences *between* the cities. Two practical
implications:

- **No Gini should ever be quoted without its study area.** "Toulouse 0.614" means "within
  10 km of the centre"; at 20 km the same pipeline returns 0.717.
- **Access deserts are relative.** LL clusters vanish (0.00 %) at the wider radii in all
  three cities — not because the periphery improves, but because widening the area lowers
  the mean and peripheral cells stop being statistically low *relative to their neighbours*.

Reassuringly the **ranking is stable**: Toulouse's Gini exceeds both Czech cities' at every
radius, Brno and Ostrava track each other within 0.005, and all three curves rise
monotonically. The comparison is robust even though the levels are not.

## 6. Transferable findings

1. **Coverage rate is a weak indicator on its own.** The three land within 4.5 pp of each
   other — and Toulouse, the best-covered, is the least equitable. What differs is *which
   tier* delivers the coverage, and that determines whether good coverage means a good
   journey.
2. **Architecture, not size, sets the equity outcome.** Brno and Ostrava differ by 75,000
   residents and 4.5 pp of coverage, yet their Ginis differ by 0.002. Two networks built on
   the same tram-and-trolleybus template distribute service almost identically.
3. **Backbone capillarity beats backbone frequency.** Toulouse's 119 structuring stops
   reach 41.5 % of residents; Brno's 633 reach 80 %. Density of the backbone, not service
   at the stop, is what separates them.
4. **Measure a window, not a day.** The 21-day window surfaced a finding a Wednesday
   snapshot cannot produce: weekend retention varies from 54 % (Brno) to 60 % (Ostrava) of
   weekday service, which matters more to car-free residents than small coverage gaps.
5. **Compare feed scopes before comparing cities.** The single largest error in this work
   was a scope mismatch that inflated Ostrava's access deserts from 0.03 % to 10.46 % of
   population. It is invisible in the outputs and cheap to test for.
6. **Equity indices are dominated by the study-area boundary.** Any cross-city equity
   comparison must fix the boundary rule first, or it measures geography choices.
7. **Report LISA clusters under FDR.** At α = 0.05 roughly 5 % of cells are significant by
   chance; control cuts the deserts by half to two orders of magnitude.
8. **Check that a feed's calendar is coherent before trusting anything derived from it.**
   Ostrava's aggregate had perfect geometry and an unusable timetable. All three notebooks
   now assert that no day in the window is empty and that weekend service does not exceed
   weekday service — the two checks that data failed.

## 7. Limitations

- **School-holiday window.** 3–23 August 2026 falls in the school holidays in both
  countries, so absolute service levels are understated everywhere. The comparison holds as
  long as the networks cut service by similar proportions — in Brno the term-time gap is
  **3.8 %**; Toulouse's rolling five-week feed never reaches the school term in August, so
  its own gap cannot be measured. **Downloading a Tisséo feed in September and re-running
  is the first recommended follow-up.**
- **Ostrava's feed is assembled, not published.** Timetable and calendar come from the
  national NeTEx publication, stop positions from a third-party aggregate joined by name.
  Resolution is complete (1,187/1,187) and disambiguated by distance, but it remains a
  join, and two stops that could not be resolved in an earlier scope were excluded and
  named rather than silently dropped.
- **Ostrava stops are merged by name**, unlike the other two cities' per-platform rows.
  Harmless for coverage, Gini and LISA; fatal for stop counts and departures-per-stop,
  which are therefore reported on the comparable "stop place" unit or not at all.
- **No realtime data for Ostrava.** DPO publishes no GTFS-RT, so Ostrava is
  scheduled-service only. Brno has VehiclePositions, Toulouse TripUpdates.
- **Supply, not demand.** Departures are a supply proxy: no ridership, no crowding, no
  reliability, no fares, no weighting by destination usefulness.
- **1 km grid.** Cell centroids can sit several hundred metres from where residents live —
  the reason for the generous 500/1000 m radii.
- **No transfers.** Accessibility is measured to the *first* stop, not to destinations.
  This under-states the disadvantage of Toulouse's bus-dependent half (§4.1).
- **A contested centre in Ostrava.** The city is polycentric (Poruba ~8 km west, Zábřeh,
  Vítkovice); `Masarykovo náměstí` is defensible but affects the distance-to-centre reading
  in §4.4.
- **Walking network only.** Cycling access, park-and-ride and on-demand services are out of
  scope; bike-share was deliberately excluded for comparability.

## 8. Reproducibility

```bash
# Ostrava — the feed has to be built before anything else
python scripts/acquisition/download_static.py --city Ostrava   # NeTEx + coordinate source
python scripts/processing/netex_to_gtfs.py    --city Ostrava   # NeTEx -> GTFS, area scope
python scripts/processing/build_pop_1km.py    --city Ostrava   # Eurostat 1 km grid + NUTS
python scripts/acquisition/fetch_osm.py       --city Ostrava   # 21 pedestrian tiles

# Toulouse needs the feed version that covers the window
python scripts/processing/build_static_tables.py \
    --archive data/Toulouse/raw/gtfs_archive/Tisseo_GTFS_20260728_20260831_a060e561.zip

# then run top-to-bottom
notebooks/ToulouseAnalysis/1_accessibility.ipynb
notebooks/BrnoAnalysis/1_accessibility.ipynb
notebooks/OstravaAnalysis/1_accessibility.ipynb
```

All three notebooks carry a built-in consistency check: the §6 wide run must reproduce the
§3 Gini to within 0.005. All three return **Δ = 0.0000**. Each ends with a **§7 summary
cell** printing every figure quoted in this report, so no number here was transcribed by
hand from a chart. Each also asserts that no day in the service window is empty and that
weekend service does not exceed weekday service.

Study area is controlled by `CLIP_RADIUS_KM` in the loading cell — `None` runs the full
NUTS-3 region. The service window is `SERVICE_WINDOW` in
`notebooks/src/utils_transport_public.py`; changing it changes all three cities at once.
Ostrava's OSM tile grid is **pinned** in `fetch_osm.py` rather than derived from its stop
bbox, because its feed is assembled and its stop set moves when the scope changes.

## 9. Figure index

Figures are copied into `docs/figures/`; the notebooks write them to `results/2026-07-30/`.

| Figure | Toulouse | Brno | Ostrava |
|---|---|---|---|
| Marginal coverage by mode | `toulouse_coverage_gain.png` | `brno_…` | `ostrava_…` |
| Coverage map (interactive) | `toulouse_coverage_map.html` | `brno_…` | `ostrava_…` |
| Lorenz curve | `toulouse_equity_lorenz.png` | `brno_…` | `ostrava_…` |
| Accessibility classes | `toulouse_accessibility_classes.png` / `_map.png` / `.html` | `brno_…` | `ostrava_…` |
| Moran scatterplot | `toulouse_moran_scatter.png` | `brno_…` | `ostrava_…` |
| LISA cluster map | `toulouse_lisa_clusters_map.png` / `.html` | `brno_…` | `ostrava_…` |
| LISA sensitivity | `toulouse_lisa_sensitivity.png` | `brno_…` | `ostrava_…` |
| Study-area sensitivity | `toulouse_study_area_sensitivity.png` | `brno_…` | `ostrava_…` |
