"""Item 9: Study A performance by period and by card category (post hoc, descriptive).

Card categories come from output/verification/subgroups.csv, which the verification pass computed from the
archived predictions (case-weighted within each group). Periods are new here and use data/final/daily.csv
(date-weighted):

  event window      the origin falls 1 to 28 days after a dated notice or release (the model's pulse is on),
                    or an event date falls inside the forecast window (information the model could not have)
  market regime     terciles of the absolute seven-day change in the geometric market index
  dispersion        terciles of the persistence error itself, a proxy for how much quotes moved that week

None of these splits was planned before the test was scored. With dozens of groups some differences will
look large by chance; they describe where the locked result came from and suggest Study B hypotheses only.

    .venv\\Scripts\\python.exe -m review.segments
"""
import datetime as dt
import json
import numpy as np
from .common import ROOT, OUT, FINAL, rows, write_csv, write_text, md_table

MODELS = ('Persistence', 'XGB', 'RHM', 'RHM_no_graph', 'XGB_name', 'XGB_shuffled')


def event_dates():
    events = json.loads((ROOT/'events.json').read_text('utf8'))+json.loads((ROOT/'events_final.json').read_text('utf8'))
    out = set()
    for e in events:
        out.add(dt.date.fromisoformat(e['published']))
        out.add(dt.date.fromisoformat(e['scheduled_release']))
    return sorted(out)


def day_block_ci(diff, block=14, reps=2000, seed=7):
    diff = np.asarray(diff, float)
    n = len(diff)
    if n < 2*block:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n-block+1, (reps, (n+block-1)//block))
    idx = (starts[:, :, None]+np.arange(block)).reshape(reps, -1)[:, :n]
    return tuple(np.quantile(diff[idx].mean(1), [.025, .975]))


def summarize(group, days):
    if not days:
        return None
    m = {k: np.array([float(d[k]) for d in days]) for k in MODELS}
    p = m['Persistence'].mean()
    graph = m['RHM']-m['RHM_no_graph']
    lo, hi = day_block_ci(graph)
    return dict(group=group, dates=len(days), cases=int(sum(int(d['n']) for d in days)),
                persistence_log_mae=round(p, 6),
                RHM_skill=f"{100*(1-m['RHM'].mean()/p):+.2f}%", XGB_skill=f"{100*(1-m['XGB'].mean()/p):+.2f}%",
                graph_effect=f'{graph.mean():+.2e}', graph_ci=f'[{lo:+.1e}, {hi:+.1e}]' if np.isfinite(lo) else 'too few dates',
                graph_helped_dates=int((graph < 0).sum()),
                name_minus_shuffled=f"{(m['XGB_name']-m['XGB_shuffled']).mean():+.2e}")


def periods(h=7):
    daily = [r for r in rows(FINAL/'daily.csv') if r['horizon'] == str(h)]
    index = {r['day']: float(r['geometric']) for r in rows(FINAL/'market_indices.csv')}
    events = event_dates()
    out = []
    for d in daily:
        o = dt.date.fromisoformat(d['origin'])
        lags = [(o-e).days for e in events]
        d['pulse'] = any(1 <= x <= 28 for x in lags)
        d['inside'] = any(-h <= x <= 0 for x in lags)
        back = str(o-dt.timedelta(days=7))
        d['market'] = abs(np.log(index[d['origin']]/index[back])) if back in index and d['origin'] in index else np.nan
        d['disp'] = float(d['Persistence'])
    ok = [d for d in daily if np.isfinite(d['market'])]
    q = np.quantile([d['market'] for d in ok], [1/3, 2/3])
    s = np.quantile([d['disp'] for d in daily], [1/3, 2/3])
    for name, test in [('all dates', lambda d: True),
                       ('event pulse active at origin', lambda d: d['pulse']),
                       ('no event pulse at origin', lambda d: not d['pulse']),
                       ('event date inside forecast window', lambda d: d['inside']),
                       ('market: calm tercile', lambda d: np.isfinite(d['market']) and d['market'] <= q[0]),
                       ('market: middle tercile', lambda d: np.isfinite(d['market']) and q[0] < d['market'] <= q[1]),
                       ('market: most volatile tercile', lambda d: np.isfinite(d['market']) and d['market'] > q[1]),
                       ('quote movement: lowest tercile', lambda d: d['disp'] <= s[0]),
                       ('quote movement: highest tercile', lambda d: d['disp'] > s[1])]:
        r = summarize(name, [d for d in daily if test(d)])
        if r:
            out.append(r)
    return out


def categories(h='7'):
    data = {}
    for r in rows(ROOT/'output/verification/subgroups.csv'):
        if r['period'] == 'test' and r['h'] == h and r['model'] in ('Persistence', 'XGB', 'RHM', 'RHM_no_graph'):
            data.setdefault((r['factor'], r['group']), {})[r['model']] = r
    out = []
    for (factor, group), m in sorted(data.items()):
        if len(m) < 4:
            continue
        p = float(m['Persistence']['log_mae'])
        out.append(dict(factor=factor, group=group, cases=int(m['RHM']['cases']), persistence_log_mae=round(p, 5),
                        RHM_skill=f"{100*(1-float(m['RHM']['log_mae'])/p):+.2f}%",
                        XGB_skill=f"{100*(1-float(m['XGB']['log_mae'])/p):+.2f}%",
                        graph_effect=f"{float(m['RHM']['log_mae'])-float(m['RHM_no_graph']['log_mae']):+.2e}",
                        coverage=f"{100*float(m['RHM']['coverage']):.1f}%" if m['RHM'].get('coverage') else ''))
    return out


def main():
    per = periods()
    cat = categories()
    write_csv(OUT/'segments-periods.csv', per)
    write_csv(OUT/'segments-categories.csv', cat)
    big = [r for r in cat if r['cases'] >= 20000]
    direct_cases = sum(r['cases'] for r in cat if r['factor'] == 'events' and r['group'] == 'direct pulse')
    all_cases = sum(r['cases'] for r in cat if r['factor'] == 'events')
    text = f"""# Where the seven-day result came from (Study A, item 9, post hoc)

Graph effect = RHM log MAE minus RHM without graph inputs; negative favours the graph. Skills are relative to
an unchanged quote. Period rows weight dates equally and give a 14-day block bootstrap interval for the graph
effect. Category rows pool cases within the group. These splits were chosen after the test was scored.

## By period

{md_table(per)}
## By card category (groups with at least 20,000 scored cases)

{md_table(big, ['factor', 'group', 'cases', 'persistence_log_mae', 'RHM_skill', 'XGB_skill', 'graph_effect', 'coverage'])}
All {len(cat)} groups, including small rarities, are in segments-categories.csv.

Cases with a direct event pulse at the origin: {direct_cases:,} of {all_cases:,} ({100*direct_cases/all_cases:.2f}%).

## Reading

- The learned models' advantage over persistence holds in every period (about 1.5% to 2.1%); it does not
  depend on the event windows or the market regime.
- The graph effect is a few hundred-thousandths of a log unit in every period, under 0.3% of persistence error.
  Two post hoc intervals exclude zero: the graph helped slightly in the weeks when quotes moved most and hurt
  slightly in the 32 weeks that contained an event date. Nine period splits were examined, the event split has
  only 32 dates for a 14-day block bootstrap, and the two point the opposite way, so neither is evidence of an
  event or network effect. Each is a candidate hypothesis for Study B.
- Direct event pulses touched about half a percent of the scored cases, which is why removing the event inputs
  changed almost nothing (see the event-sparsity check in output/review/study-b.md).
- The gain over persistence is concentrated where quotes move: cards with 10 or more quote changes in the prior
  30 days, cards under $1, cards under three years old, volatile cards and Double Rares. Cards with stickier
  quotes (fewer than 10 changes, $5 and up, ten years and older) show roughly zero skill.
- Interval coverage is right on average but not by group: volatile cards are over-covered (about 93%) and the
  calmest cards and Special Illustration Rares are under-covered (about 75% and 63%). A single 80% range should
  not be read as card-specific.
- Category differences are descriptive. A Study B test of any of them must name the subgroup and the contrast
  before scoring new dates.
"""
    write_text(OUT/'segments.md', text)
    print(text[:6000])


if __name__ == '__main__':
    main()
