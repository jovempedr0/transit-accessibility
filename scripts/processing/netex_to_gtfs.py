"""
Convert the Czech national **NeTEx** publication into a city GTFS feed.

Why this exists
---------------
Ostrava has no operator-published GTFS, and the third-party aggregate that does carry
it has an unusable calendar: DPO's services there span only 26 Jan – 30 Mar 2026, 46 %
of trips have no active date at all, the best Wednesday carries 586 trips where a real
weekday carries ~8,000, and Sunday outranks weekday. Every metric in
`1_accessibility.ipynb` from §3 onwards is derived from scheduled departures, so that
feed cannot support the analysis.

CIS JŘ — the national timetable authority, `portal.cisjr.cz/pub/netex/` — publishes the
same timetables as NeTEx (EPIP profile), and *its* calendar is correct: `ValidDayBits`
bitmaps mark the exact operating days and honour public holidays (5–6 July 2026 are
zeroed). Two publications are needed per city:

    NeTEx_DrahyMestske.zip          urban rail — trams and trolleybuses
    NeTEx_VerejnaLinkovaDoprava.zip public line transport — buses

One XML file per (line, validity period), so a line appears more than once.

The one thing NeTEx does not give us
------------------------------------
`<Location/>` is empty in every file — there are no coordinates anywhere in the
publication. Since the analysis is entirely spatial, stop positions are joined by
**name** from the aggregate's `stops.txt`, whose *geometry* was never in doubt (only its
calendar was). The join is not naive: NeTEx abbreviates districts and facility words
(`Mar.Hory` for `Mariánské Hory`, `žel.st.` for `železniční stanice`), so matching runs
exact → expanded-abbreviation → (town, final component) → conservative fuzzy within the
same town. That resolves 562 of 563 DPO stops.

A stop that cannot be located is **reported and counted**, never silently dropped: a
missing stop makes the population around it read as "uncovered", which is exactly the
silent-failure mode that the truncated-OSM-tile incident produced earlier in this
project. `--min-resolved` fails the run if the rate falls below the threshold.

Run:  python scripts/processing/netex_to_gtfs.py --city Ostrava
"""
import argparse
import csv
import re
import sys
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from difflib import get_close_matches
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

from loadmodel import sources, study_area

NS = {'n': 'http://www.netex.org.uk/netex'}

# Ostrava line numbering: PublicCode is 915 + the public line number, and the number
# says the mode — trams 1–19, buses 21–99, trolleybuses 101–113. Verified against the
# aggregate's routes.txt, whose route_type per line is correct (16 tram / 12 trolleybus
# / 64 bus). GTFS route_type: 0 tram, 3 bus, 11 trolleybus.
LINE_BASE = 915000


def route_type_for(line_no: int) -> int:
    if 1 <= line_no <= 19:
        return 0
    if 100 <= line_no <= 199:
        return 11
    return 3


ABBREV = {
    'aut.nádr.': 'autobusové nádraží', 'žel.st.': 'železniční stanice',
    'žel.zast.': 'železniční zastávka', 'rozc.': 'rozcestí', 'rest.': 'restaurace',
    'křiž.': 'křižovatka', 'nám.': 'náměstí', 'pz': 'průmyslová zóna',
    'mar.hory': 'mariánské hory', 'mor.ostrava': 'moravská ostrava',
    'slez.ostrava': 'slezská ostrava', 'sl.ostrava': 'slezská ostrava',
    'kult.dům': 'kulturní dům',
    'sídl.': 'sídliště', 'zast.': 'zastávka', 'st.': 'stanice',
}


def norm(s: str) -> str:
    """Case/whitespace/comma-insensitive key. Empty name components collapse away:
    NeTEx writes `Ostrava,,most M.Sýkory` where the aggregate writes one comma."""
    s = unicodedata.normalize('NFC', str(s)).strip().lower()
    s = re.sub(r'\s*,\s*', ',', s)
    s = re.sub(r',+', ',', s).strip(',')
    return re.sub(r'\s+', ' ', s)


def expand(k: str) -> str:
    for a, b in sorted(ABBREV.items(), key=lambda kv: -len(kv[0])):
        k = k.replace(a, b)
    return re.sub(r'\s+', ' ', k)


def _km(lat, lon, lat0, lon0):
    """Haversine distance in km."""
    import math
    p = math.pi / 180
    a = (0.5 - math.cos((lat0 - lat) * p) / 2
         + math.cos(lat * p) * math.cos(lat0 * p) * (1 - math.cos((lon0 - lon) * p)) / 2)
    return 12742 * math.asin(math.sqrt(a))


class StopLocator:
    """Resolve a NeTEx stop name to (lat, lon) from a located stop table.

    Disambiguates by distance to the study-area centre, and that is not a nicety:
    Czech village names repeat across the country, so a plain first-match put
    `Dolní Lhota` 129 km away near Brno instead of in the Ostrava suburb of the same
    name. Candidates beyond `max_km` are refused outright rather than trusted — a
    stop in the wrong place invents coverage where there is none.
    """

    def __init__(self, stops: pd.DataFrame, centre, max_km: float = 60.0):
        self.centre, self.max_km = centre, max_km
        self.exact, self.ends, self.bytown = defaultdict(list), defaultdict(list), defaultdict(list)
        for n, la, lo in zip(stops.stop_name, stops.stop_lat, stops.stop_lon):
            if _km(la, lo, *centre) > max_km:
                continue                     # not plausibly in this city's region
            for k in {norm(n), expand(norm(n))}:
                self.exact[k].append((la, lo))
                p = k.split(',')
                self.ends[(p[0], p[-1])].append((la, lo))
                self.bytown[p[0]].append((k, la, lo))
        self.how = defaultdict(int)
        self.ambiguous = {}

    def _nearest(self, cands, name=None):
        best = min(cands, key=lambda c: _km(c[0], c[1], *self.centre))
        if name is not None and len(cands) > 1:
            spread = max(_km(c[0], c[1], *self.centre) for c in cands) - \
                     min(_km(c[0], c[1], *self.centre) for c in cands)
            if spread > 5.0:
                self.ambiguous[name] = (len(cands), round(spread, 1))
        return best

    def __call__(self, name: str):
        for k in (norm(name), expand(norm(name))):
            if self.exact.get(k):
                self.how['exact'] += 1
                return self._nearest(self.exact[k], name)
            p = k.split(',')
            cand = self.ends.get((p[0], p[-1]), [])
            if cand:
                self.how['town+final'] += 1
                return self._nearest(cand, name)
        k = expand(norm(name))
        pool = self.bytown.get(k.split(',')[0], [])
        if pool:
            m = get_close_matches(k, [q[0] for q in pool], n=1, cutoff=0.84)
            if m:
                self.how['fuzzy'] += 1
                return self._nearest([(q[1], q[2]) for q in pool if q[0] == m[0]], name)
        self.how['unresolved'] += 1
        return None


def _text(el, path):
    f = el.find(path, NS)
    return f.text if f is not None and f.text else None


def _ref(el, path):
    f = el.find(path, NS)
    return f.get('ref') if f is not None else None


def parse_file(xml: bytes):
    """One NeTEx line file -> (operator, line_code, stop names, journeys, calendar)."""
    root = ET.fromstring(xml)
    operator = _text(root, './/n:Operator/n:LegalName')

    line = root.find('.//n:Line', NS)
    if line is None:
        return None
    line_code = _text(line, 'n:PublicCode')

    stop_name = {sp.get('id'): _text(sp, 'n:Name')
                 for sp in root.findall('.//n:ScheduledStopPoint', NS)}

    # journey pattern -> ordered points; and point id -> (order, stop point ref)
    point = {}
    for pat in root.findall('.//n:ServiceJourneyPattern', NS):
        for sp in pat.findall('.//n:StopPointInJourneyPattern', NS):
            point[sp.get('id')] = (int(sp.get('order')),
                                   _ref(sp, 'n:ScheduledStopPointRef'))

    # calendar: DayType -> set of dates it runs on
    periods = {}
    for op in root.findall('.//n:UicOperatingPeriod', NS):
        frm = _text(op, 'n:FromDate')
        bits = _text(op, 'n:ValidDayBits') or ''
        d0 = date.fromisoformat(frm[:10])
        periods[op.get('id')] = {d0 + timedelta(days=i)
                                 for i, b in enumerate(bits) if b == '1'}
    daytype_dates = defaultdict(set)
    for a in root.findall('.//n:DayTypeAssignment', NS):
        dt, pr = _ref(a, 'n:DayTypeRef'), _ref(a, 'n:OperatingPeriodRef')
        avail = (_text(a, 'n:isAvailable') or 'true').lower() != 'false'
        days = periods.get(pr, set())
        if avail:
            daytype_dates[dt] |= days
        else:
            daytype_dates[dt] -= days

    journeys = []
    for sj in root.findall('.//n:ServiceJourney', NS):
        dt = _ref(sj, 'n:dayTypes/n:DayTypeRef')
        calls = []
        for tp in sj.findall('.//n:TimetabledPassingTime', NS):
            pid = _ref(tp, 'n:StopPointInJourneyPatternRef')
            if pid not in point:
                continue
            order, ssp = point[pid]
            arr, dep = _text(tp, 'n:ArrivalTime'), _text(tp, 'n:DepartureTime')
            calls.append((order, ssp, arr or dep, dep or arr, dep is None))
        if len(calls) >= 2:
            calls.sort(key=lambda c: c[0])
            journeys.append((sj.get('id'), dt, calls))
    return operator, line_code, stop_name, journeys, daytype_dates


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--city', default='Ostrava', choices=tuple(sources.CITIES))
    ap.add_argument('--min-resolved', type=float, default=0.99,
                    help='fail if fewer than this share of stops get coordinates')
    ap.add_argument('--scope', choices=('area', 'operator'), default='area',
                    help="'area' keeps every line calling inside the study area — the "
                         "integrated-system scope that matches Brno's IDS JMK feed. "
                         "'operator' keeps only the city operator's own lines.")
    ap.add_argument('--radius-km', type=float, default=21.0,
                    help='keep lines and stop calls within this radius of the centre '
                         '(21 km covers the notebook\'s widest 20 km recorte)')
    args = ap.parse_args(argv)

    city = sources.city(args.city)
    src = city.raw / 'netex'
    zips = sorted(src.glob('*.zip'))
    if not zips:
        sys.exit(f'no NeTEx zips in {src} — run acquisition/download_static.py '
                 f'--city {args.city} first')
    sa = study_area.area(args.city)
    centre, R = sa.centre, args.radius_km
    located = pd.read_csv(city.aggregate_dir / 'stops.txt').dropna(
        subset=['stop_lat', 'stop_lon', 'stop_name'])
    locate = StopLocator(located, centre)
    want = (city.operator_legal_name or '').lower()

    # Stops inside the study radius, and the town names they sit in. The town list is
    # the cheap byte-level prefilter: of 12 801 national bus files, only a handful even
    # mention a town in this region, and decoding the rest would dominate the runtime.
    near = located[[_km(a, b, *centre) <= R
                    for a, b in zip(located.stop_lat, located.stop_lon)]]
    near_names = set()
    for n in near.stop_name:
        near_names |= {norm(n), expand(norm(n))}
    towns = sorted({norm(n).split(',')[0] for n in near.stop_name if len(norm(n)) > 2})
    town_bytes = [t.encode() for t in towns]
    print(f'study area: {len(near):,} located stops within {R:.0f} km of the centre, '
          f'in {len(towns)} municipalities')

    def in_area(nm):
        k = norm(nm)
        return k in near_names or expand(k) in near_names

    routes, trips, stop_times = {}, [], []
    svc_dates, stop_ids, coords = {}, {}, {}
    unresolved, n_files, operators = set(), 0, defaultdict(int)

    for zp in zips:
        urban = 'DrahyMestske' in zp.name         # trams/trolleybuses vs buses
        with zipfile.ZipFile(zp) as z:
            for member in z.namelist():
                raw = z.read(member)
                low = raw.lower()
                if args.scope == 'operator':
                    if want.encode() not in low:
                        continue
                elif not any(t in low for t in town_bytes):
                    continue
                out = parse_file(raw)
                if out is None:
                    continue
                operator, line_code, names, journeys, dt_dates = out
                if not line_code:
                    continue
                if args.scope == 'operator':
                    if not operator or want not in operator.lower():
                        continue
                elif not any(nm and in_area(nm) for nm in names.values()):
                    continue          # line never calls inside the study area
                n_files += 1
                operators[operator or '?'] += 1

                # Mode: urban rail is tram/trolleybus (Ostrava numbers them 9150xx /
                # 9151xx); everything in the line-transport publication is a bus.
                try:
                    line_no = int(line_code) - LINE_BASE
                except ValueError:
                    line_no = None
                if urban and line_no is not None and 0 < line_no < 200:
                    rtype, short = route_type_for(line_no), str(line_no)
                else:
                    rtype, short = (0 if urban else 3), str(line_code)
                rid = f'R{line_code}'
                routes[rid] = (short, rtype)

                for ssp, nm in names.items():
                    if ssp in stop_ids or nm is None:
                        continue
                    xy = locate(nm)
                    if xy is None:
                        if in_area(nm):
                            unresolved.add(nm)
                        continue
                    if _km(xy[0], xy[1], *centre) > R:
                        continue      # outside the study area — not emitted
                    key = norm(nm)
                    sid = coords.setdefault(key, (f'S{len(coords)}', nm, xy))[0]
                    stop_ids[ssp] = sid

                for sj_id, dt, calls in journeys:
                    dates = frozenset(dt_dates.get(dt, ()))
                    if not dates:
                        continue
                    # The terminal call is decided on the FULL journey, before clipping:
                    # a regional line truncated at the study boundary must not have its
                    # boundary stop marked "no pickup" as if the trip ended there.
                    last_order = max(o for o, *_ in calls)
                    kept = [(o, stop_ids[s], a, d, last or o == last_order)
                            for o, s, a, d, last in calls if s in stop_ids]
                    if len(kept) < 2:
                        continue
                    sid_svc = svc_dates.setdefault(dates, f'SVC{len(svc_dates)}')
                    tid = f'{Path(member).stem[-30:]}:{sj_id.rsplit(":", 1)[-1]}'
                    trips.append((tid, rid, sid_svc))
                    for seq, (_, s, a, d, last) in enumerate(kept, start=1):
                        stop_times.append((tid, s, seq, a, d, 1 if last else 0))

    total = len(coords) + len(unresolved)
    rate = len(coords) / total if total else 0
    print(f'{n_files} NeTEx line files for {city.operator}')
    print(f'stop coordinate resolution: {dict(locate.how)}')
    print(f'  {len(coords)}/{total} distinct stops located ({100 * rate:.1f}%)')
    for nm in sorted(unresolved):
        print(f'  UNRESOLVED, excluded: {nm}')
    if locate.ambiguous:
        print(f'  {len(locate.ambiguous)} name(s) had candidates >5 km apart; '
              f'nearest to the centre was taken:')
        for nm, (n, spread) in sorted(locate.ambiguous.items())[:10]:
            print(f'    {nm}  ({n} candidates, {spread} km spread)')
    far = max((_km(xy[0], xy[1], *study_area.area(args.city).centre)
               for _, _, xy in coords.values()), default=0)
    print(f'  farthest located stop: {far:.1f} km from the centre')
    if rate < args.min_resolved:
        sys.exit(f'resolution {100 * rate:.1f}% below --min-resolved '
                 f'{100 * args.min_resolved:.0f}% — refusing to write a feed with '
                 f'holes that would read as uncovered population')

    dst = city.gtfs_static_dir
    dst.mkdir(parents=True, exist_ok=True)

    def write(name, header, rows):
        with open(dst / name, 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.writer(fh)
            w.writerow(header)
            w.writerows(rows)
        print(f'  -> {name:20s} {len(rows):>9,} rows')

    write('agency.txt', ['agency_id', 'agency_name', 'agency_url', 'agency_timezone'],
          [[city.operator, city.operator_legal_name, 'https://www.dpo.cz', city.tz]])
    write('routes.txt', ['route_id', 'agency_id', 'route_short_name', 'route_type'],
          [[r, city.operator, sn, rt] for r, (sn, rt) in sorted(routes.items())])
    print(f'  ({len(operators)} operator(s): ' +
          ', '.join(f'{k} {v}' for k, v in
                    sorted(operators.items(), key=lambda kv: -kv[1])[:4]) + ' ...)')
    write('stops.txt', ['stop_id', 'stop_name', 'stop_lat', 'stop_lon', 'location_type'],
          [[sid, nm, f'{xy[0]:.6f}', f'{xy[1]:.6f}', 0]
           for sid, nm, xy in sorted(coords.values())])
    write('trips.txt', ['route_id', 'service_id', 'trip_id'],
          [[r, s, t] for t, r, s in trips])
    write('stop_times.txt',
          ['trip_id', 'stop_id', 'stop_sequence', 'arrival_time', 'departure_time',
           'pickup_type'], stop_times)
    write('calendar_dates.txt', ['service_id', 'date', 'exception_type'],
          [[sid, d.strftime('%Y%m%d'), 1]
           for dates, sid in svc_dates.items() for d in sorted(dates)])

    by_mode = defaultdict(int)
    for _, (sn, rt) in routes.items():
        by_mode[rt] += 1
    MODE = {0: 'tram', 3: 'bus', 11: 'trolleybus'}
    print(f'\nroutes by mode: ' +
          ' | '.join(f'{MODE.get(k, k)} {v}' for k, v in sorted(by_mode.items())))
    print(f'{len(trips):,} trips | {len(stop_times):,} stop_times | '
          f'{len(svc_dates)} distinct service patterns')
    print('DONE')


if __name__ == '__main__':
    sys.exit(main())
