"""Items 5 and 6: a larger, dated event register and event-specific, relation-specific response estimates.

Register. Study A used 16 first-party notices (events.json, events_final.json). The catalog's release_date
field (history.sqlite, table sets) gives a dated release for every expansion. For the 15 expansions in both
sources the two dates agree exactly, which is the reliability check used here. Releases with fewer than 10
study products, or with the catalog's placeholder date (the catalog snapshot day), are left out because their
content cannot be characterised. The register keeps each record's source and type.

Exposure. A release of set g exposes an older printing i (outside g) through a relation when they share it:
  species      i's validated species is featured in g (on two or more of g's study products)
  illustrator  i's illustrator drew at least one of g's study products
  name         i's normalised name key appears among g's products (Study A's heuristic)
A first-party announcement exposes printings whose name key matches a named entity (Study A's rule).

Response. Daily abnormal log return = the printing's log change minus the mean change of all quoted printings
that day. For each event and relation, average over exposed printings by event day (-14 to +42), then average
over events with equal weight. Intervals resample events (2,000 draws). A response curve
A * 2^(-(day-1)/H) for days 1..D is fitted over a grid of half-lives H and durations D; Study A fixed H = 7,
D = 28 for every event and relation.

Estimation uses events whose 42-day window ends by June 30, 2026 (before the Study A test). Events from July to
November 2026 are a retrospective holdout: they show whether an estimate repeats, nothing more.

    .venv\\Scripts\\python.exe -m study_b.events
"""
import csv
import datetime as dt
import json
import sqlite3
import numpy as np
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))
from review.common import OUT, write_csv, write_text, md_table      # noqa: E402
from study_b.entities import validate                               # noqa: E402

START = dt.date(2024, 2, 8)
DEV_END = dt.date(2026, 6, 30)
LAGS = np.arange(-60, 43)
DRIFT = (LAGS >= -60) & (LAGS <= -15)     # each exposed group's own trend, measured before any anticipation
WINDOWS = [('pre (-14..-1)', -14, -1), ('day 0', 0, 0), ('1..7', 1, 7), ('8..28', 8, 28), ('1..28', 1, 28),
           ('29..42', 29, 42)]


def day(d):
    return (d-START).days


def register():
    first = json.loads((ROOT/'events.json').read_text('utf8'))+json.loads((ROOT/'events_final.json').read_text('utf8'))
    for e in first:
        if e['expansion'] == 'Pitch Black':
            e['group_id'] = 24688
    with (ROOT/'data/final/variants.csv').open(encoding='utf8') as f:
        variants = list(csv.DictReader(f))
    size = defaultdict(int)
    for r in variants:
        size[int(r['group_id'])] += 1
    db = sqlite3.connect('file:'+(ROOT/'data/history.sqlite').as_posix()+'?mode=ro', uri=True)
    sets = db.execute('SELECT group_id, name, release_date FROM sets').fetchall()
    # The catalog gives undated groups its own snapshot day; the most common date is that placeholder.
    catalog_day = max(set(r[2][:10] for r in sets if r[2]), key=lambda d: sum(x[2] and x[2][:10] == d for x in sets))
    out, checks = [], []
    by_group = {e['group_id']: e for e in first}
    for e in first:
        if e['published'] != e['scheduled_release']:
            out.append(dict(type='announcement', source='first-party notice', date=e['published'],
                            group_id=e['group_id'], name=e['expansion'], entities='|'.join(e['entities'])))
    for gid, name, rel in sets:
        if not rel:
            continue
        d = rel[:10]
        if d == catalog_day or not ('2024-02-08' <= d <= '2026-12-16') or size[gid] < 10:
            continue
        fp = by_group.get(gid)
        if fp:
            checks.append(dict(expansion=fp['expansion'], first_party_release=fp['scheduled_release'],
                               catalog_release=d, agree=fp['scheduled_release'] == d))
        out.append(dict(type='release', source='first-party notice and catalog' if fp else 'catalog only',
                        date=d, group_id=gid, name=name, entities='|'.join(fp['entities']) if fp else ''))
    for e in first:     # first-party releases the catalog filter dropped (none expected)
        if e['scheduled_release'] <= '2026-12-16' and not any(r['type'] == 'release' and r['group_id'] == e['group_id'] for r in out):
            out.append(dict(type='release', source='first-party notice', date=e['scheduled_release'],
                            group_id=e['group_id'], name=e['expansion'], entities='|'.join(e['entities'])))
    out.sort(key=lambda r: (r['date'], r['type']))
    return out, checks, variants


def exposures(events, variants, table):
    group = np.array([int(r['group_id']) for r in variants])
    product = np.array([int(r['product_id']) for r in variants])
    name = np.array([r['name_key'] for r in variants])
    species = [set(filter(None, table.get(int(p), {}).get('species', '').split('|'))) for p in product]
    artist = np.array([table.get(int(p), {}).get('artist', '') for p in product])
    out = []
    for e in events:
        g = e['group_id']
        inside = group == g
        older = ~inside
        if e['type'] == 'release':
            count = defaultdict(int)
            for i in np.flatnonzero(inside):
                for s in species[i]:
                    count[s] += 1
            featured = {s for s, n in count.items() if n >= 2}
            artists = set(artist[inside]) - {''}
            names = set(name[inside])
            masks = {'species': older & np.array([bool(s & featured) for s in species]),
                     'illustrator': older & np.isin(artist, list(artists)),
                     'name': older & np.isin(name, list(names))}
        else:
            ent = [x.casefold() for x in e['entities'].split('|') if x]
            masks = {'name': older & np.isin(name, ent)}
        for rel, mask in masks.items():
            out.append((e, rel, mask))
    return out


def abnormal(prices):
    r = np.log(prices[1:]/prices[:-1])
    r = np.vstack([np.full((1, prices.shape[1]), np.nan), r])
    return r-np.nanmean(r, axis=1, keepdims=True)


def curves(ar, exposed):
    rows_ = []
    for e, rel, mask in exposed:
        d = day(dt.date.fromisoformat(e['date']))
        idx = np.flatnonzero(mask)
        if len(idx) == 0:
            continue
        aar = np.full(len(LAGS), np.nan)
        for k, lag in enumerate(LAGS):
            t = d+lag
            if 1 <= t < len(ar):
                vals = ar[t, idx]
                if np.isfinite(vals).any():
                    aar[k] = np.nanmean(vals)
        rows_.append(dict(event=e, relation=rel, exposed=len(idx), aar=aar))
    return rows_


def fit_kernel(mean_aar):
    """Least-squares amplitude for A * 2^(-(day-1)/H) on days 1..D; grid search over H and D."""
    days = LAGS[LAGS >= 1]
    y = mean_aar[LAGS >= 1]
    ok = np.isfinite(y)
    best, study_a = None, None
    for H in (1, 2, 3, 5, 7, 10, 14, 21, 28, 56):
        for D in (7, 14, 28, 42):
            k = np.where(days <= D, 2.**(-(days-1)/H), 0.)
            A = float((k[ok]@y[ok])/max(k[ok]@k[ok], 1e-12))
            sse = float(np.sum((y[ok]-A*k[ok])**2))
            if best is None or sse < best[0]:
                best = (sse, H, D, A)
            if (H, D) == (7, 28):
                study_a = (sse, A)
    return best, study_a, float(np.sum(y[ok]**2))


def summarise(rows_, label, rng, adjust=False):
    out, kernels = [], []
    for (typ, rel) in sorted({(r['event']['type'], r['relation']) for r in rows_}):
        group = [r for r in rows_ if r['event']['type'] == typ and r['relation'] == rel]
        A = np.array([r['aar'] for r in group])
        if adjust:
            A = A-np.nanmean(A[:, DRIFT], axis=1, keepdims=True)
        n = len(group)
        if n < 3:
            continue
        mean = np.nanmean(A, axis=0)
        boots = np.array([np.nanmean(A[rng.integers(0, n, n)], axis=0) for _ in range(2000)])
        row = dict(sample=label, returns='trend-adjusted' if adjust else 'market-adjusted', event_type=typ, relation=rel, events=n,
                   median_exposed=int(np.median([r['exposed'] for r in group])))
        for name, a, b in WINDOWS:
            sel = (LAGS >= a) & (LAGS <= b)
            car = np.nansum(mean[sel])
            lo, hi = np.nanquantile(np.nansum(boots[:, sel], axis=1), [.025, .975])
            row[f'CAR {name}'] = f'{100*car:+.2f}% [{100*lo:+.2f}, {100*hi:+.2f}]'
        out.append(row)
        best, study_a, null = fit_kernel(mean)
        lo, hi = np.quantile([fit_kernel(b)[0][3] for b in boots[:300]], [.025, .975])
        kernels.append(dict(sample=label, returns='trend-adjusted' if adjust else 'market-adjusted', event_type=typ, relation=rel, events=n, best_half_life=best[1],
                            best_duration=best[2], amplitude=f'{100*best[3]:+.3f}%/day',
                            amplitude_ci=f'[{100*lo:+.3f}, {100*hi:+.3f}]',
                            fit_gain_vs_zero=f'{100*(1-best[0]/null):.1f}%' if null else '',
                            studyA_kernel_gain_vs_zero=f'{100*(1-study_a[0]/null):.1f}%' if null else '',
                            studyA_amplitude=f'{100*study_a[1]:+.3f}%/day'))
    return out, kernels


def main():
    events, checks, variants = register()
    table, _ = validate()
    prices = np.load(ROOT/'output/verification/panel.npy', mmap_mode='r')
    ar = abnormal(np.asarray(prices, dtype='f8'))
    exposed = exposures(events, variants, table)
    rows_ = curves(ar, exposed)
    est = [r for r in rows_ if dt.date.fromisoformat(r['event']['date'])+dt.timedelta(days=42) <= DEV_END]
    hold = [r for r in rows_ if dt.date.fromisoformat(r['event']['date']) > DEV_END]
    rng = np.random.default_rng(20261218)
    car_est, k_est = summarise(est, 'estimation (to June 2026)', rng)
    car_hold, k_hold = summarise(hold, 'holdout (July to November 2026)', rng)
    adj_est, ka_est = summarise(est, 'estimation (to June 2026)', rng, adjust=True)
    adj_hold, ka_hold = summarise(hold, 'holdout (July to November 2026)', rng, adjust=True)
    car_est, car_hold = car_est+adj_est, car_hold+adj_hold
    k_est, k_hold = k_est+ka_est, k_hold+ka_hold
    write_csv(OUT/'event-register.csv', events)
    write_csv(OUT/'event-date-check.csv', checks)
    write_csv(OUT/'event-responses.csv', car_est+car_hold)
    write_csv(OUT/'event-kernels.csv', k_est+k_hold)
    curve_rows = []
    for (typ, rel) in sorted({(r['event']['type'], r['relation']) for r in est}):
        group = [r for r in est if r['event']['type'] == typ and r['relation'] == rel]
        mean = np.nanmean(np.array([r['aar'] for r in group]), axis=0)
        for lag, v in zip(LAGS, mean):
            curve_rows.append(dict(event_type=typ, relation=rel, day=int(lag), mean_abnormal_return=float(v)))
    write_csv(OUT/'event-curves.csv', curve_rows)
    counts = defaultdict(int)
    for e in events:
        counts[e['type'], e['source']] += 1
    agree = sum(c['agree'] for c in checks)
    text = f"""# Event register and event-specific responses (Study B, items 5 and 6)

## Register

Study A: 16 first-party notices. Expanded register: {len(events)} dated records.

{md_table([dict(type=t, source=s, records=n) for (t, s), n in sorted(counts.items())])}
Date check: for {len(checks)} expansions in both sources the catalog release date equals the first-party release
date in {agree} cases. Full list in event-register.csv. Catalog-only releases add sets the first-party list
missed (for example Black Bolt, White Flare and Ascended Heroes). Dates are days, not times, and the catalog is
a December 2026 snapshot, so a release date that was changed earlier would not show.

Not added: Pokémon Presents broadcasts, set reveals, rotation and banned-card announcements, reprint
announcements and tournament results. Each has a dated first-party source and can be collected the same way
(published date, URL, named entities, type), but they were not verified in this pass.

## Cumulative abnormal returns of exposed older printings

Average over events (equal weight), in log points; brackets are 95% event-bootstrap intervals. Market-adjusted
returns subtract the day's mean change across all printings. Trend-adjusted returns also subtract each exposed
group's own average abnormal return over days -60 to -15, so a card group that was already rising does not
look like a response.

{md_table(car_est+car_hold)}
## Fitted response curves

best_half_life and best_duration minimise squared error of the mean daily abnormal return over days 1 to 42.
fit_gain_vs_zero is the share of that squared error explained relative to a zero response; the same for Study
A's fixed kernel (half-life 7 days, 28 days). An amplitude interval that includes zero means the decay
parameters are not identified for that event type and relation.

{md_table(k_est+k_hold)}
## Reading

- Register: 37 dated records (13 announcements, 24 releases). The 15 releases in both sources have identical
  dates; 9 releases come from the catalog only (Black Bolt, White Flare, Ascended Heroes, promotional lines).
- Announcements (12 in the estimation window, matched by name, median 98 printings): exposed printings were
  already rising in the 14 days before (+1.61%). After removing each group's earlier trend, days 1 to 28 still
  show +2.06% [+0.74, +3.45], mostly in days 8 to 28. The best-fitting shape is the slowest on the grid
  (half-life 56 days), a drift rather than a seven-day decay. Twelve events, and the named Pokemon are chosen
  by the publisher, so this may be selection of already popular names rather than a response.
- Releases (15 to 18 events): a small rise in days 1 to 7 for all three relations (trend-adjusted +0.23% to
  +0.41%, intervals above zero), then nothing or a reversal in days 8 to 28 (species -0.71% [-1.15, -0.30]).
  Best shape: half-life 1 day, duration 7. It did not repeat in the July to November 2026 releases (3 to 5
  events, days 1 to 7 between -0.65% and +0.01%). A release brings marketplace activity, which refreshes stale
  reference quotes, so a short bump may be quote updating rather than a change in value.
- Illustrator exposure is broad (median 4,622 printings, about 30% of the panel) and leans to illustrators active
  in new sets, so it is confounded with card age.
- Neither event type fits a common seven-day half-life and 28-day duration. The best-fitting kernels were chosen
  on the same events they describe, so their fit_gain values are optimistic. Any kernel carried forward must be
  written into the Study B protocol before a prospective test; the holdout rows are a retrospective consistency
  check, not a test.
"""
    write_text(OUT/'study-b-events.md', text)
    print(text)


if __name__ == '__main__':
    main()
