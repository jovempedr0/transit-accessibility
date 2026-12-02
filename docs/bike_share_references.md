# Bike-share analysis — methodological references

Literature anchors for the VéloToulouse (GBFS) analysis: station-level state,
coverage/accessibility, service quality and the planned temporal work. Grouped
by the analysis stage they support.

> ⚠️ **Verify before citing.** These entries were compiled to guide the
> methodology; confirm each author list, year, volume, pages and DOI against the
> publisher/DOI record before using them in the internship report. Summaries of
> the **foundational** papers are from established knowledge; summaries of the
> **recent** papers are from the abstract or a July 2026 web search (a few are
> paywalled — the summary then reflects scope, not verified numeric results).

---

# Foundational method papers

Older by design — cited for the *origin* of each method the pipeline uses.

## Overview / literature synthesis

- **Fishman, E., Washington, S., Haworth, N. (2013).** *Bike Share: A Synthesis
  of the Literature.* Transport Reviews, 33(2), 148–165.
  DOI: 10.1080/01441647.2013.775612
  **Summary:** Review of the early bike-share literature — adoption drivers,
  health/environmental impacts, barriers to use, and the core operational
  problems (notably rebalancing and safety). Sets the field's research agenda.

## Coverage & station siting (network-based catchment)

- **García-Palomares, J. C., Gutiérrez, J., Latorre, M. (2012).** *Optimizing the
  location of stations in bike-sharing programs: A GIS approach.* Applied
  Geography, 35(1–2), 235–246. DOI: 10.1016/j.apgeog.2012.07.002
  **Summary:** GIS method that estimates spatial demand from population/activity,
  builds **network-based catchment areas**, and uses location–allocation to site
  stations and size their capacity. Basis for using walking-network distance
  rather than Euclidean buffers and for weighting coverage by population.
  → supports `net_dist_to_stations` and the INSEE population-coverage cells.

## Temporal classification of stations (occupancy profiles)

- **O'Brien, O., Cheshire, J., Batty, M. (2014).** *Mining bicycle sharing data
  for generating insights into sustainable transport systems.* Journal of
  Transport Geography, 34, 262–273. DOI: 10.1016/j.jtrangeo.2013.06.007
  **Summary:** Mines occupancy data from dozens of global systems and derives a
  station "signature" from each station's **daily occupancy profile**, then
  classifies stations (e.g. commuter vs leisure) and compares systems worldwide.
  → the canonical method for the planned occupancy-clustering stage.

## Service level & rebalancing (availability as a probability)

- **Raviv, T., Kolka, O. (2013).** *Optimal inventory management of a bike-sharing
  station.* IIE Transactions, 45(10), 1077–1093.
  DOI: 10.1080/0740817X.2013.770186
  **Summary:** Models a single station as an inventory system, defines expected
  user dissatisfaction as a function of the starting bike count (shortages of
  both bikes and docks), and derives the **optimal initial inventory**. Formal
  basis for reading `dry`/`full` as a *probability of service*, not a snapshot.

- **Schuijbroek, J., Hampshire, R. C., van Hoeve, W.-J. (2017).** *Inventory
  rebalancing and vehicle routing in bike sharing systems.* European Journal of
  Operational Research, 257(3), 992–1004. DOI: 10.1016/j.ejor.2016.08.029
  **Summary:** Derives per-station **service-level requirements** from demand
  distributions and couples them with vehicle routing for rebalancing, solved via
  a clustering heuristic that builds self-sufficient station clusters and routes.

## Spatial statistics (rigorous cluster detection)

- **Moran, P. A. P. (1950).** *Notes on continuous stochastic phenomena.*
  Biometrika, 37(1/2), 17–23. DOI: 10.2307/2332142
  **Summary:** Introduces **Moran's I**, the standard global statistic for
  spatial autocorrelation — whether nearby locations have similar values.

- **Anselin, L. (1995).** *Local Indicators of Spatial Association — LISA.*
  Geographical Analysis, 27(2), 93–115.
  DOI: 10.1111/j.1538-4632.1995.tb00338.x
  **Summary:** Introduces **LISA** (local Moran's I), decomposing global
  autocorrelation into local hot/cold-spot clusters with significance tests —
  locates *where* clustering occurs instead of reading a map by eye.

### How these map to the code

| Stage | Function / artifact | Reference |
|---|---|---|
| Per-station state, breakdown, dry/full | `station_state` (`utils_bike_analysis.py`) | Raviv & Kolka 2013 |
| Network walking distance to stations | `net_dist_to_stations` | García-Palomares et al. 2012 |
| Population coverage (INSEE Filosofi) | `build_pop_parquet` + coverage cells | García-Palomares et al. 2012 |
| Recurring GBFS collection | `collect_velo.py` (enables everything temporal) | O'Brien et al. 2014 |
| Occupancy profiles / clustering *(planned)* | — | O'Brien et al. 2014 |
| Rebalancing / stockout duration *(planned)* | — | Raviv & Kolka 2013; Schuijbroek et al. 2017 |
| Spatial cluster tests *(planned)* | — | Moran 1950; Anselin 1995 |

---

# Recent literature (2020–2025)

Current state of the art, by theme. **Confirm authors/year/DOI at each link.**
Preprints (arXiv) may since have appeared in a journal.

## Real-time GBFS data / mining large availability datasets

- *Data-driven insights into (E-)bike-sharing: mining a large-scale dataset on
  usage and urban characteristics.* **Transportation** (Springer), 2025.
  DOI: 10.1007/s11116-025-10661-2
  **Summary:** Mines a very large open (e-)bike-share dataset (per the search
  abstract, on the order of tens of millions of km across ~260 systems with
  ~100+ urban predictors) for descriptive patterns and performance modelling
  linking usage to urban characteristics. Closest in spirit to this pipeline.

- *Single- vs. Dual-Policy Reinforcement Learning for Dynamic Bike Rebalancing.*
  arXiv:2402.03589, 2024
  **Summary:** Compares a single deep-Q-network that jointly learns inventory and
  routing against a **dual policy** that decouples the two; the dual policy
  significantly reduces lost demand and beats the baselines. *(abstract read)*

## Equity of access (pairs with the INSEE population layer)

- *Global comparison of urban bike-sharing accessibility across 40 cities.*
  **Scientific Reports**, 2024. DOI: 10.1038/s41598-024-70706-x
  **Summary:** Benchmarks station accessibility across 40 cities to compare how
  equitably systems are distributed — useful to position Toulouse against peers.
  *(scope from title/search; verify specific findings)*

- *Exploring the production of spatial inequality in dockless bicycle sharing in
  Shenzhen.* **Journal of Transport Geography**, 2024.
  https://www.sciencedirect.com/science/article/pii/S0966692324001649
  **Summary:** Case study of how spatial inequality in dockless bike-share
  availability is produced, linking bike distribution to socioeconomic geography.
  *(scope from title/search)*

## Demand prediction (ML / graph neural networks)

- *Bike-sharing systems for sustainable cities: Demand prediction using graph
  neural networks and spatial aggregation.* **Sustainable Cities and Society**,
  2025. https://www.sciencedirect.com/science/article/pii/S2210670725003555
  **Summary:** Predicts station-level demand with graph neural networks plus
  spatial aggregation of neighbouring stations to capture spatial dependence.
  *(scope from title/search)*

- *Deep trip generation with graph neural networks for bike sharing system
  expansion.* arXiv:2303.11977, 2023
  **Summary:** Predicts demand at **new** stations during system expansion by
  building localized graphs around candidate sites (stations + built-environment
  features) with attention; outperforms traditional methods on New York City
  data and informs siting/capacity planning. *(abstract read)*

## Multimodal integration (bike-share as first/last mile of transit)

- Ye et al. *A Systematic Review of the Coopetition Relationship between
  Bike-Sharing and Public Transit.* **Journal of Advanced Transportation**, 2024.
  DOI: 10.1155/2024/6681895
  **Summary:** Systematic review of when bike-share **complements** vs
  **competes with** public transit (feeder vs substitute), synthesizing evidence
  and open questions. Directly relevant to the bike × GTFS crossover.
  *(scope from title/search)*

- *Bikesharing: the first- and last-mile service of public transportation?
  Evidence from an origin–destination perspective.* **Transportation Research
  Part A**, 2024.
  https://www.sciencedirect.com/science/article/abs/pii/S0965856424002106
  **Summary:** Uses origin–destination trip data to test whether bike-share acts
  as a first/last-mile feeder to transit, and how connection distance affects
  that role. *(scope from title/search)*

## Multi-criteria decision analysis (MCDA) for station siting

- *A GIS-MCDM Method for Ranking Potential Station Locations in the Expansion of
  Bike-Sharing Systems.* **Axioms** (MDPI), 2022. DOI: 10.3390/axioms11060263
  **Summary:** Integrates GIS with **AHP + TOPSIS** to weight spatial criteria
  and rank candidate station sites for new or expanding systems. *(from search)*

- *Geo-fence planning for dockless bike-sharing systems: a GIS-based
  multi-criteria decision analysis framework.* **Urban Informatics** (Springer),
  2022. DOI: 10.1007/s44212-022-00013-1
  **Summary:** GIS-MCDA framework using **AHP + VIKOR** to derive optimal
  geo-fence (parking) locations for dockless bike-share. *(from search)*

## Large language models in transportation

- *A survey of large language models in transportation planning: modelling,
  design and decision-making.* **Transportmetrica A**, 2026.
  DOI: 10.1080/23249935.2026.2631152
  **Summary:** Survey (~61 papers) of LLM use across transportation planning —
  problem formulation, solution generation and evaluation — mapping the gap at
  the city-scale/long-term planning level. *(scope from search)*

- *Beyond words: evaluating large language models in transportation planning.*
  **Geo-spatial Information Science**, 2025. DOI: 10.1080/10095020.2025.2493073
  **Summary:** Evaluates how well LLMs perform on transportation-planning tasks
  (reasoning/decision support), probing their reliability and limits.
  **Already in `docs/` of this repo** (PDF). *(scope from title)*

- *Large Language Models for Traffic and Transportation Research.*
  arXiv:2503.21330, 2025
  **Summary:** Reviews LLM methodologies and applications across traffic/transport
  research (2023–2025) — including autonomous driving and travel prediction —
  identifies research gaps and future directions. *(abstract read)*
