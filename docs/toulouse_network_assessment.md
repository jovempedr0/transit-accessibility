# Toulouse — network assessment: current state

Consolidation of what has been measured and verified before building the load
model proper. Date: 2026-07-29.

Parameter sources: [`vehicle_capacity.md`](vehicle_capacity.md) ·
[`demand_anchors.md`](demand_anchors.md)

---

## 1. Network structure

Derived from the Tisséo static GTFS (121 routes, 28,608 trips, 5,738 stops,
569,485 `stop_times` records).

| | unique segments | % of segments | trips in feed |
|---|---|---|---|
| metro (A, B) | 58 | 1.4% | 11,708 |
| tram (T1) | 51 | 1.2% | 521 |
| cable car (Téléo) | 4 | 0.1% | 1,156 |
| bus | 4,158 | 97.4% | 15,223 |
| **total** | **4,271** | | **28,608** |

**Supply concentration:** 50% of all supply sits on **418 segments (9.8%)**;
80% on 1,670 (39.1%).

**The network is metro-centric.** 58 segments — 1.4% of the network — concentrate
~40% of all trips. It is a funnel: load has few places to go, and saturation
tends to be sharp and localised. (Contrast with Brno, tram-distributed: 353
tram segments + 351 trolleybus segments.)

**Extent:** no stop beyond 30 km from the Capitole; 96.3% within 20 km.
This defines the study clip and limits external demand to the P+R channel
(17 car parks, 6,406 spaces — a ceiling of ~1.8% of daily demand).

---

## 2. Supply verified against an official figure ✅

Vehicle-km computed from the GTFS (via `shape_dist_traveled`, 100% populated),
by day type, over the window in which the feed has fully defined service
(21/07 to 17/08/2026):

| day type | veh-km/day | days |
|---|---|---|
| weekday | 100,508 | 20 |
| Saturday | 70,501 | 4 |
| Sunday | 43,265 | 4 |
| **weighted weekly average** | **88,044** | → **32.1 M/year** |

Tisséo publishes **36.4 M veh-km (2021)** = 99,726/day. **Feed/official ratio: 0.88.**

### ⚠️ The feed is summer service — and that matters

The 12% gap is not a processing error: it is the **summer service reduction**.
The feed covers 21/07 to 24/08. Two checks confirm that the processing is
correct:

- 15/08 (Assumption, a French public holiday) runs on the Sunday timetable — the
  feed and the calculation respect the holiday.
- From 18/08 only 1,156 trips and 3,459 veh-km remain, exactly the Téléo alone:
  this is the feed-definition *taper*, not a real drop in service. Excluded from
  the calculation window.

**The consequence is a systematic mismatch that must be corrected or declared in
the model:** the feed's supply is summer service (−12%), while the anchors' demand
comes from the EMC² 2023, collected from **September to February** — term time.
And term time is precisely when public transport demand peaks: study trips have a
39% modal share and 42% of validations are by young people.

Pairing term-time demand with summer supply **inflates saturation at both ends**.
Options: obtain a September feed, scale supply by 1/0.88, or declare the bias
and treat it as an upper bound.

---

## 3. Offered capacity — Wednesday 29/07/2026

| mode | trips | veh-km | seat-km | % veh-km | % seat-km |
|---|---|---|---|---|---|
| metro | 1,456 | 15,337 | 3,985,481 | 15% | **31%** |
| tram | 286 | 3,519 | 745,966 | 3% | 6% |
| cable car | 1,156 | 3,459 | 121,052 | 3% | 1% |
| bus | 7,386 | 79,556 | 7,893,973 | **78%** | 62% |
| **total** | **10,284** | **101,871** | **12,746,472** | | |

**The metro delivers 31% of the capacity with 15% of the vehicle-km.** It is the
network's productivity lever — and, conversely, its single point of failure.

---

## 4. End-to-end consistency check ✅

Cross-checking the three independent layers — network (GTFS), capacity (real
fleets) and demand (EMC² 2023):

```
supply   12,746,472 seat-km/day   (summer)
demand      559,000 trips/day × mean distance
```

| mean public transport trip distance | pax-km/day | occupancy rate |
|---|---|---|
| 6 km | 3,354,000 | 26.3% |
| **7 km** (EMC² mean, all modes) | **3,913,000** | **30.7%** |
| 8 km | 4,472,000 | 35.1% |
| 9 km | 5,031,000 | 39.5% |

Correcting supply to the annual level (÷0.88): **27.0%** at 7 km.

Real public transport networks operate at an average occupancy rate of 15–30%
(the value is low because the offered capacity includes both directions, all
hours and all segments, whereas demand concentrates in one direction, at the peak
and on central segments). **27% falls exactly in the expected range.**

The three layers — built from entirely independent sources — are mutually
consistent. This validates the whole chain before any modelling.

---

## 5. Zone system

456 zones · 207,936 OD pairs · 1,285,258 inhabitants within 30 km.

Resolution and merge threshold chosen by a **comparative study**, not by
arbitrary choice (`scripts/studies/`, CSVs in `results/2026-07-29/`):

- **Resolution** `((8,1),(16,2),(24,3),(30,4))` — beats 6 alternatives: at the
  same cost as the initial zoning, it reduces the access error by 16%, the p95
  tail by 21% and the ring drift by 56%.
- **Merge threshold 400 inhabitants** — knee of the cost × distortion curve
  (above it the marginal efficiency halves). 160 zones merged, **zero crossing a
  ring boundary**.

Calibration of the EMC² rings by population:

| ring | radius | population obtained | EMC² | error |
|---|---|---|---|---|
| Toulouse | < 6.0 km | 509,165 | 507,000 | +0.4% |
| 1st ring | < 16.1 km | 479,235 | 479,000 | +0.0% |
| 2nd ring | < 24.7 km | 200,048 | 200,000 | +0.0% |
| 3rd ring | < 30.0 km | 99,258 | 215,000 | **−53.8%** |

The 3rd ring is truncated by the 30 km clip (275 communes extend out to ~38 km).
Accepted deliberately: there is **no** Tisséo stop beyond 30 km, so this
population does not access the network from home — its contribution ceiling is
~1.8% via P+R. Extending the clip would cost +52% in OD pairs to gain precision
in a ring irrelevant to the load. Residual population drift between rings:
**1.07%**.

---

## 6. What does not exist yet

Everything above is **substrate and verification** — no load estimate has been
produced yet. Still to build:

| block | status |
|---|---|
| network graph (stop-line nodes, boarding/waiting arcs) | not started |
| demand model (generation, distribution, mode choice) | not started |
| N1 — static equilibrium with crowding feedback | not started |
| MAP-Elites search → adversarial envelope per segment | not started |
| N2 — day event simulation, verification | not started |

### Methodological decisions already settled

- **Fitness:** adversarial envelope (min–max range per segment, not a single value)
- **Genome:** strictly parametric; shrank from ~15 to 6–9 free genes, because the
  EMC² anchors made the distance decay, the transfer rate (1.42), the mobility
  (3.48/day) and the attractor structure measured
- **Engine:** N1 sweeps the space (~20 thousand evaluations), N2 verifies the extremes
- **Network:** enters as an external scenario dimension, not as genes
- **α anchored on:** 21% (public transport modal share in the Toulouse commune),
  not 12% (aggregate, diluted by the outer rings without network)
