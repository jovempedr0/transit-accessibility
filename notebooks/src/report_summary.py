"""Block of numbers quoted by `docs/secondment_report_accessibility_*.md`.

It was replicated as a code cell in §7 of the three accessibility notebooks —
~40 identical lines, varying only the city label. It lives here, not in the notebook,
for two reasons: it avoids a fourth divergent copy, and it keeps the internal mechanics
of how each report number is assembled out of the material sent to third parties.

The notebook calls `print_report_summary(...)` with the objects it already has in hand —
no value is recomputed, only formatted and printed.
"""
from utils_transport_public import SERVICE_WINDOW

import accessibility as acc


def print_report_summary(pop, feed, cells, graph, gain, gini_value, no_stop, bottom50,
                         median_service, churn, moran_i, sens, rec):
    """Print the report's block of numbers and the clip-sensitivity table.

    Parameters:
        pop: `StudyPopulation` returned by `acc.load_population`.
        feed: `Feed` returned by `acc.load_feed`.
        cells: `pop.cells` already enriched by notebook sections 2-5 (needs
            `ind`, `c_struct` and `covered`).
        graph: `WalkGraph` from section 1.
        gain: marginal-gain-per-layer table, from section 2.1.
        gini_value, no_stop, bottom50, median_service, churn: scalar values from
            sections 3-4 (Gini, population with no stop, bottom tail, median accessible
            service, AHP vs equal-weights reclassification).
        moran_i, sens: global I and the LISA sensitivity table from section 5.
        rec: clip-radius sensitivity table from section 6.
    """
    total_pop = cells['ind'].sum()
    covered_pop = cells.loc[cells['covered'], 'ind'].sum()
    area_km2 = len(cells)                                   # 1 km cells -> km^2
    dep_struct = feed.departures_of(feed.struct).mean() / feed.n_days
    dep_feeder = feed.departures_of(feed.feeder).mean() / feed.n_days
    weekday, weekend = feed.weekday_weekend
    struct_only = 100 * cells.loc[cells['c_struct'], 'ind'].sum() / total_pop
    nodes, edges = graph.size
    base = sens.loc['queen · 1st · 1 km · α=.05 (baseline)']
    fdr = sens.loc['queen · 1st · 1 km · FDR q=.05']

    acc.print_summary([
        ('CITY', pop.label),
        ('window', f'{SERVICE_WINDOW[0]}-{SERVICE_WINDOW[1]} ({feed.n_days} days)'),
        ('cells / inhabitants', f'{len(cells):,} / {total_pop:,.0f}'),
        ('mean density', f'{total_pop / area_km2:,.0f} inh/km2'),
        ('feeder / struct stops', f'{len(feed.feeder):,} / {len(feed.struct):,}  (struct share '
                                  f'{100 * len(feed.struct) / (len(feed.feeder) + len(feed.struct)):.1f}%)'),
        ('stops per 100k inh', f'{1e5 * len(feed.stops) / total_pop:,.0f}'),
        ('departures/day (total)', f'{feed.departures.sum() / feed.n_days:,.0f}'),
        ('  per 1,000 inhabitants', f'{1000 * feed.departures.sum() / feed.n_days / total_pop:,.0f}'),
        ('departures/stop/day', f'structuring {dep_struct:,.0f} | feeder {dep_feeder:,.0f}'),
        ('trips/day wd | we', f'{weekday:,.0f} | {weekend:,.0f}  ({100 * weekend / weekday:.0f}%)'),
        ('walking graph', f'{nodes:,} nodes / {edges:,} edges'),
        ('', None),
        ('COVERAGE', f'{100 * covered_pop / total_pop:.1f}% ({covered_pop:,.0f}) | uncovered '
                     f'{100 * (total_pop - covered_pop) / total_pop:.1f}% ({total_pop - covered_pop:,.0f})'),
        ('  structuring tier alone', f'{struct_only:.1f}%'),
        ('  feeder marginal gain', f"+{gain.loc['+ Feeder', 'marginal_%']:.1f} pp"),
        ('', None),
        ('EQUITY  Gini', f'{gini_value:.3f}'),
        ('  no stop in range', f'{100 * no_stop / total_pop:.1f}%'),
        ('  least-served 50% reach', f'{100 * bottom50:.1f}%'),
        ('  median dep/day (served)', f'{median_service / feed.n_days:,.0f}'),
        ('  AHP vs equal reclass', f'{100 * churn / total_pop:.1f}%'),
        ('', None),
        ("SPATIAL Moran's I", f'{moran_i:.3f}'),
        ('  HH  a=.05', f'{int(base["HH"])} cells | {base["HH pop%"]:.1f}%'),
        ('  LL  a=.05', f'{int(base["LL"])} cells | {base["LL pop%"]:.2f}%'),
        ('  HH  FDR', f'{int(fdr["HH"])} cells | {fdr["HH pop%"]:.1f}%'),
        ('  LL  FDR', f'{int(fdr["LL"])} cells | {fdr["LL pop%"]:.2f}%'),
        ('  HL+LH a=.05 | FDR', f'{int(base["HL"] + base["LH"])} | {int(fdr["HL"] + fdr["LH"])}'),
        ('  I range (7 specs)', f"{sens['I'].min():.3f}-{sens['I'].max():.3f}"),
        ('  HH pop% range', f"{sens['HH pop%'].min():.1f}-{sens['HH pop%'].max():.1f}%"),
        ('  LL pop% range', f"{sens['LL pop%'].min():.2f}-{sens['LL pop%'].max():.2f}%"),
        ('', None),
        ('STUDY-AREA SENSITIVITY', None),
    ])
    print(rec[['Gini', 'bottom 50%', 'no stop %', 'covered %', "Moran's I"]].round(3).to_string())
