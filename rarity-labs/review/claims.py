"""Item 1: check every reported number against the archived outputs.

Each claim names the document, the sentence or table cell that states a number, and the archived value it
should equal after the document's own rounding. Nothing is recomputed from raw prices here: the archived
outputs were themselves reproduced by verify_final.py and the verification package. A second pass lists
every number in each document that no registered claim covers, so nothing is silently skipped.

    .venv\\Scripts\\python.exe -m review.claims
Writes output/review/claims.csv and output/review/claims.md.
"""
import math
import re
from pathlib import Path
from .common import ROOT, OUT, FINAL, RESEARCH, DEV, HORIZONS, table, load, rows, write_csv, write_text, md_table

PAPER = ROOT/'QMon-paper.md'
README = ROOT.parent/'README.md'
BRIEFING = ROOT.parent/'QMon-briefing.md'
DIRECTION = ROOT/'output/direction-review.md'
LABELS = {1: '1 day', 3: '3 days', 7: '7 days', 14: '14 days', 30: '30 days'}


# ---------------------------------------------------------------- formats (documents use U+2212 for minus)
def comma(v): return f'{int(round(v)):,}'
def pct(d): return lambda v: f'{100*v:.{d}f}%'
def fix(d): return lambda v: f'{v:.{d}f}'
def usd(d): return lambda v: f'${v:,.{d}f}'
def same(v): return str(v)


def norm(s):
    return s.replace('\u2212', '-').replace('\u2009', '').replace('\xa0', ' ').strip()


# ---------------------------------------------------------------- archived facts
def facts():
    res = table(FINAL/'results.csv', 'horizon', 'model')
    val = table(RESEARCH/'experiments/validation.csv', 'horizon', 'model')
    paired = table(FINAL/'paired_7d.csv', 'model', 'reference')
    cal = table(FINAL/'calibration.csv', 'horizon')
    tails = table(ROOT/'output/interval_tails.csv', 'horizon')
    sim = table(FINAL/'simulation.csv', 'scenario', 'policy')
    db = load(ROOT/'output/verification/database.json')
    ver = load(FINAL/'verification.json')
    index = rows(FINAL/'market_indices.csv')[-1]
    daily = [r for r in rows(FINAL/'daily.csv') if r['horizon'] == '7']
    weights = {h: load(RESEARCH/f'experiments/walk_{h}d.json')['weights'] for h in HORIZONS}
    folds = load(FINAL/'test_7d.json')['folds']
    gdelt = load(ROOT/'data/alternative/2026-12-17.json')
    dev = table(DEV/'summary.csv', 'h', 'model')
    audit = load(ROOT/'data/history.audit.json')

    def r(h, m, k): return res[str(h), m][k]
    F = dict(days=audit['expected_days'], models=len({m for (h, m) in res if h == '7'}),
             pilot=db['pilot'], source=db['source'], matched=db['matched'], unmatched=db['unmatched'],
             cards=db['cards'], printings=db['printings'], null=db['null'], screened=db['screened'],
             positive=db['positive'], train_prices=db['training']['prices'],
             train_printings=db['training']['printings'], train_groups=db['training']['groups'],
             q10=db['training']['quantiles'][0], q50=db['training']['quantiles'][1], q90=db['training']['quantiles'][2],
             flat1=db['training']['1']['flat'], flat7=db['training']['7']['flat'],
             validation_pairs=sum(val[str(h), 'Persistence']['scored'] for h in HORIZONS),
             geometric=float(index['geometric']), weighted=float(index['price_weighted']),
             dev_persist7=val['7', 'Persistence']['log_mae'], dev_rhm7=val['7', 'RHM']['log_mae'],
             dev_skill7=val['7', 'RHM']['skill'],
             w7_xgb=weights[7]['XGB_full'], w1_persist=weights[1]['Persistence'],
             last_origin7=max(x['origin'] for x in daily), quote_pairs=ver['quote_pairs_checked'],
             blocks=math.ceil(len(daily)/14),
             usd_persist=r(7, 'Persistence', 'usd_mae'), usd_xgb=r(7, 'XGB', 'usd_mae'), usd_rhm=r(7, 'RHM', 'usd_mae'),
             gbm_usd7=r(7, 'GBM', 'usd_mae'),
             rhm_vs_p=paired['RHM', 'Persistence'], xgb_vs_p=paired['XGB', 'Persistence'],
             graph=paired['RHM', 'RHM_no_graph'], events=paired['RHM', 'RHM_no_events'],
             spread=paired['RHM', 'RHM_no_spread'], name=paired['XGB_name', 'XGB_shuffled'],
             width7=cal['7']['width_usd'], width30=cal['30']['width_usd'],
             fold_first=folds[0]['training_rows'], fold_last=folds[-1]['training_rows'],
             gdelt_batches=gdelt['batches'], gdelt_docs=gdelt['batch_document_count'], gdelt_hits=gdelt['distinct_hits'])
    F['wins_rhm'] = sum(float(x['RHM']) < float(x['Persistence']) for x in daily)
    F['wins_xgb'] = sum(float(x['XGB']) < float(x['Persistence']) for x in daily)
    F['graph_helped'] = sum(float(x['RHM']) < float(x['RHM_no_graph']) for x in daily)
    F['event_ties'] = sum(float(x['RHM']) == float(x['RHM_no_events']) for x in daily)
    return F, res, val, cal, tails, sim, dev


# ---------------------------------------------------------------- claims
def build():
    F, res, val, cal, tails, sim, dev = facts()
    claims = []

    def C(doc, pattern, value, fmt, note=''):
        claims.append(dict(doc=doc, kind='text', pattern=pattern, value=value, fmt=fmt, note=note))

    def T(doc, row, col, value, fmt, note=''):
        claims.append(dict(doc=doc, kind='table', pattern=row, col=col, value=value, fmt=fmt, note=note))

    def R(h, m, k): return res[str(h), m][k]
    P = PAPER
    # Abstract and introduction
    C(P, r'Evidence from (?P<v>[\d,]+) days', F['days'], comma)
    C(P, r'We compare (?P<v>\d+) forecasting rules', F['models'], same)
    C(P, r'On (?P<v>[\d,]+) printing-date pairs', R(7, 'RHM', 'scored'), comma)
    C(P, r'pairs from (?P<v>\d+) held-out forecast dates', R(7, 'RHM', 'origins'), comma)
    C(P, r'reduced mean absolute log error by (?P<v>[\d.]+%)', R(7, 'RHM', 'skill'), pct(2))
    C(P, r'raised error by just (?P<v>[\d.]+) log units', -F['graph']['delta'], fix(8))
    C(P, r'hypothetical \$1,000 to (?P<v>\$[\d,.]+)', sim['central', 'RHM']['terminal_usd'], usd(2))
    # Section 1
    C(P, r'all (?P<v>[\d,]+) available daily TCGCSV archives', F['days'], comma)
    C(P, r'contains (?P<v>\d+) separately stored rows', F['pilot'], same)
    for label, key in [('Source price rows', 'source'), ('Rows matched to catalog entries', 'matched'),
                       ('Unmatched rows', 'unmatched'), ('Matched quotes missing a market price', 'null'),
                       ('Screened rows before the positive-price check', 'screened')]:
        T(P, label, 1, F[key], comma)
    T(P, 'Matched products / printings', 1, f"{F['cards']:,} / {F['printings']:,}", same)
    C(P, r'Through December 2025, (?P<v>[\d,]+) positive', F['train_prices'], comma)
    C(P, r'represented (?P<v>[\d,]+) printings', F['train_printings'], comma)
    C(P, r'printings in (?P<v>\d+) groups', F['train_groups'], same)
    C(P, r'The median was (?P<v>\$[\d.]+)', F['q50'], usd(2))
    C(P, r'percentiles were (?P<v>\$[\d.]+) and', F['q10'], usd(2))
    C(P, r'percentiles were \$[\d.]+ and (?P<v>\$[\d.]+)', F['q90'], usd(2))
    C(P, r'(?P<v>[\d.]+%) stayed unchanged over one day', F['flat1'], pct(2))
    C(P, r'one day and (?P<v>[\d.]+%) over seven days', F['flat7'], pct(2))
    # Section 2
    C(P, r'We reconciled (?P<v>[\d,]+) validation pairs', F['validation_pairs'], comma)
    C(P, r'geometric index of (?P<v>[\d.]+) by', F['geometric'], fix(2))
    C(P, r'sums gave (?P<v>[\d.]+)\.', F['weighted'], fix(2))
    # Section 4
    C(P, r'fitted weight on the expanded XGBoost model was effectively (?P<v>\d+%)', F['w7_xgb'], pct(0))
    C(P, r'At one day, persistence took (?P<v>about half)', F['w1_persist'],
      lambda v: 'about half' if abs(v-.5) < .01 else f'{v:.3f}')
    C(P, r'persistence scored (?P<v>[\d.]+) at seven days', F['dev_persist7'], fix(6))
    C(P, r'RHM scored (?P<v>[\d.]+), a', F['dev_rhm7'], fix(6))
    C(P, r'a (?P<v>[\d.]+%) reduction', F['dev_skill7'], pct(2))
    C(P, r'sign flips of the (?P<v>\d+) nonoverlapping', F['blocks'], same)
    # Section 5
    C(P, r'The last seven-day origin was (?P<v>December \d+)', F['last_origin7'],
      lambda v: 'December %d' % int(v[-2:]))
    C(P, r'daily losses for (?P<v>\d+) specifications', F['models'], same)
    C(P, r'matched (?P<v>[\d,]+) sampled origin', F['quote_pairs'], comma)
    for h in HORIZONS:
        T(P, LABELS[h], 1, R(h, 'RHM', 'origins'), comma)
        T(P, LABELS[h], 2, R(h, 'RHM', 'scored'), comma)
        T(P, LABELS[h], 3, R(h, 'Persistence', 'log_mae'), fix(6))
        T(P, LABELS[h], 4, R(h, 'XGB', 'log_mae'), fix(6))
        T(P, LABELS[h], 5, R(h, 'RHM', 'log_mae'), fix(6))
        T(P, LABELS[h], 6, R(h, 'RHM', 'skill'), pct(2))
    C(P, r'beat persistence in average log error on every one of the (?P<v>\d+) seven-day', F['wins_rhm'], same,
      'Also requires the XGBoost count to be the same.')
    C(P, r'every one of the (?P<v>\d+) seven-day origins', F['wins_xgb'], same)
    C(P, r'For RHM the difference was (?P<v>-[\d.]+) with', F['rhm_vs_p']['delta'], fix(6))
    C(P, r'95% interval from (?P<v>-[\d.]+) to -', F['rhm_vs_p']['lower14'], fix(6))
    C(P, r'95% interval from -[\d.]+ to (?P<v>-[\d.]+) and', F['rhm_vs_p']['upper14'], fix(6))
    C(P, r'Holm-adjusted p = (?P<v>[\d.]+)\.', F['rhm_vs_p']['p_holm'], fix(4))
    C(P, r'(?P<v>\$[\d.]+) for persistence', F['usd_persist'], usd(5))
    C(P, r'(?P<v>\$[\d.]+) for price-only XGBoost', F['usd_xgb'], usd(5))
    C(P, r'(?P<v>\$[\d.]+) for RHM\.', F['usd_rhm'], usd(5))
    # Section 6, Table 4
    for label, m in [('Unchanged price', 'Persistence'), ('Kalman level', 'Kalman'), ('Ridge regression', 'Ridge'),
                     ('Mean reversion', 'OU'), ('GBM', 'GBM'), ('Jump rule', 'Jump'), ('Graph-only ridge', 'Graph'),
                     ('LightGBM', 'LightGBM'), ('XGBoost, prices and market', 'XGB'), ('XGBoost plus graph', 'XGB_graph'),
                     ('RHM without graph', 'RHM_no_graph'), ('RHM without events', 'RHM_no_events'),
                     ('RHM without propagation', 'RHM_no_spread'), ('RHM with all historical inputs', 'RHM')]:
        T(P, label, 1, R(7, m, 'log_mae'), fix(8))
        T(P, label, 2, R(7, m, 'skill'), lambda v: pct(2)(0. if abs(v) < 5e-7 else v))
    C(P, r'The primary graph difference was (?P<v>-[\d.]+) with', F['graph']['delta'], fix(8))
    C(P, r'interval of \[(?P<v>-[\d.]+),', F['graph']['lower14'], fix(8))
    C(P, r'interval of \[-[\d.]+, (?P<v>[\d.]+)\]', F['graph']['upper14'], fix(8))
    C(P, r'and adjusted p = (?P<v>[\d.]+)\.', F['graph']['p_holm'], fix(2))
    C(P, r'28-day blocks gave \[(?P<v>-[\d.]+),', F['graph']['lower28'], fix(8))
    C(P, r'28-day blocks gave \[-[\d.]+, (?P<v>[\d.]+)\]', F['graph']['upper28'], fix(8))
    C(P, r'same average difference of (?P<v>-[\d.]+)\.', F['events']['delta'], fix(8),
      'The propagation ablation must give the same value.')
    C(P, r'same average difference of (?P<v>-[\d.]+)\.', F['spread']['delta'], fix(8))
    # Section 7
    C(P, r'The graph helped on (?P<v>\d+) of', F['graph_helped'], same)
    C(P, r'helped on \d+ of (?P<v>\d+) dates', R(7, 'RHM', 'origins'), comma)
    C(P, r'shuffled-name control by (?P<v>[\d.]+),', F['name']['delta'], fix(8))
    C(P, r'event ablation tied on (?P<v>\d+) dates', F['event_ties'], same)
    for h in HORIZONS:
        T(P, LABELS[h] + ' | ' + pct(2)(cal[str(h)]['coverage']), 1, cal[str(h)]['coverage'], pct(2))
        T(P, LABELS[h] + ' | ' + pct(2)(cal[str(h)]['coverage']), 2, tails[str(h)]['median'], usd(2))
        T(P, LABELS[h] + ' | ' + pct(2)(cal[str(h)]['coverage']), 3, tails[str(h)]['p95'], usd(2))
        T(P, LABELS[h] + ' | ' + pct(2)(cal[str(h)]['coverage']), 4, tails[str(h)]['over_10000'], comma)
    C(P, r'date-weighted mean width was (?P<v>\$[\d.]+)\.', F['width7'], usd(2))
    C(P, r'mean width exceeded (?P<v>\$[\d,]+)\.', F['width30'],
      lambda v: '$916,000' if 916000 < v < 917000 else usd(0)(v))
    C(P, r'mean absolute dollar error above (?P<v>\$\d+ million)', F['gbm_usd7'],
      lambda v: '$%d million' % (v//1e6))
    # Section 8
    from economics import SCENARIOS
    for label, key in [('Low', 'low'), ('Central', 'central'), ('Stress', 'stress')]:
        fee, spread, ship, delay, changes = SCENARIOS[key]
        T(P, label + ' | ' + pct(0)(fee), 1, fee, pct(0))
        T(P, label + ' | ' + pct(0)(fee), 2, spread, pct(0))
        T(P, label + ' | ' + pct(0)(fee), 3, ship, usd(2))
        T(P, label + ' | ' + pct(0)(fee), 4, f'{delay} days', same)
        T(P, label + ' | ' + pct(0)(fee), 5, changes, same)
    for label, m in [('Cash', 'Cash'), ('Random starting basket held to end', 'BuyHold'), ('Mean reversion', 'OU'),
                     ('Price-only XGBoost', 'XGB'), ('RHM ranked purchases', 'RHM'), ('RHM with cost hurdle', 'RHM_net')]:
        for col, sc in enumerate(['low', 'central', 'stress'], 1):
            T(P, label + ' | $', col, sim[sc, m]['terminal_usd'], usd(2))
    C(P, r'completed (?P<v>\d+) positions', sim['central', 'RHM']['positions'], comma)
    C(P, r'across (?P<v>\d+) cycles', sim['central', 'RHM']['rounds'], comma)
    C(P, r'and lost (?P<v>[\d.]+%)\.', -sim['central', 'RHM']['net_return'], pct(2))
    C(P, r'sampled (?P<v>\d+) English GDELT batches', F['gdelt_batches'], same)
    C(P, r'Among (?P<v>[\d,]+) batch document records', F['gdelt_docs'], comma)

    # README (public, GitHub)
    D = README
    T(D, 'Unchanged price', 1, R(7, 'Persistence', 'log_mae'), fix(8))
    T(D, 'Unchanged price', 2, F['usd_persist'], usd(5))
    T(D, 'XGBoost with financial inputs', 1, R(7, 'XGB', 'log_mae'), fix(8))
    T(D, 'XGBoost with financial inputs', 2, F['usd_xgb'], usd(5))
    T(D, 'XGBoost with financial inputs', 3, R(7, 'XGB', 'skill'), pct(2))
    T(D, 'Rarity Hybrid Model with historical inputs', 1, R(7, 'RHM', 'log_mae'), fix(8))
    T(D, 'Rarity Hybrid Model with historical inputs', 2, F['usd_rhm'], usd(5))
    C(D, r'test covers (?P<v>[\d,]+) observed outcomes', R(7, 'RHM', 'scored'), comma)
    C(D, r'The July fit used (?P<v>[\d,]+) training cases', F['fold_first'], comma)
    C(D, r'The December fit used (?P<v>[\d,]+)\.', F['fold_last'], comma)
    C(D, r'difference of (?P<v>-[\d.]+) in log MAE', F['graph']['delta'], fix(8))
    C(D, r'covered (?P<v>[\d.]+%) of cases by date', cal['7']['coverage'], pct(2))
    C(D, r'but (?P<v>\d+) individual intervals exceeded', tails['7']['over_10000'], comma)
    C(D, r'left (?P<v>\$[\d.]+) of \$1,000', sim['central', 'RHM']['terminal_usd'], usd(2))
    C(D, r'Of (?P<v>[\d,]+) source rows', F['source'], comma)
    C(D, r'Of those, (?P<v>[\d,]+) had positive prices', F['positive'], comma)

    # Briefing (private study guide)
    B = BRIEFING
    C(B, r'all (?P<v>[\d,]+) daily archives', F['days'], comma)
    C(B, r'built (?P<v>\d+) forecasting methods', F['models'], same)
    C(B, r'(?P<v>[\d.]+%) of quotes are unchanged from one day', F['flat1'], pct(1))
    C(B, r'and (?P<v>[\d.]+%) are unchanged after a week', F['flat7'], pct(1))
    C(B, r'reached \*\*(?P<v>[\d.]+)\*\* by December 16', F['geometric'], fix(1))
    C(B, r'total prices reached \*\*(?P<v>[\d.]+)\*\*', F['weighted'], fix(1))
    for h in HORIZONS:
        lab = ('**%s**' % LABELS[h]) if h == 7 else LABELS[h]
        T(B, lab, 3, R(h, 'RHM', 'skill'), (lambda v: '**%s**' % pct(2)(v)) if h == 7 else pct(2))
    C(B, r'Seven-day 80% ranges captured \*\*(?P<v>[\d.]+%)\*\*', cal['7']['coverage'], pct(2))
    C(B, r'average seven-day width was (?P<v>\$[\d.]+)', F['width7'], usd(2))
    C(B, r'\| RHM top picks \| (?P<v>\$[\d,.]+) \|', sim['low', 'RHM']['terminal_usd'], usd(2))
    C(B, r'\| Mean reversion \| (?P<v>\$[\d,.]+) \|', sim['low', 'OU']['terminal_usd'], usd(2))
    C(B, r'\| Random basket, held \| (?P<v>\$[\d,.]+) \|', sim['low', 'BuyHold']['terminal_usd'], usd(2))
    C(B, r"RHM's picks \*\*lost (?P<v>\d+%)\*\*", -sim['central', 'RHM']['net_return'], pct(0))

    # Direction review (private, output/)
    for h, row in [(1, '1 | -'), (3, '3 | -'), (7, '7 | +'), (30, '30 | +')]:
        for col, m in [(1, 'v2'), (2, 'full_direct'), (3, 'price'), (4, 'RHM')]:
            claims.append(dict(doc=DIRECTION, kind='table', pattern=row, col=col, value=dev[str(h), m]['skill'],
                               fmt=lambda v: ('+' if v >= 0 else '-') + f'{abs(100*v):.2f}%', note='direction table'))
    entities = (ROOT/'data/prospective/entities/report.md').read_text(encoding='utf8')
    ill = re.search(r'with an illustrator: [\d,]+ \(([\d.]+)%\)', entities).group(1)
    dex = re.search(r'Pokédex number: [\d,]+ \(([\d.]+)%\)', entities).group(1)
    C(DIRECTION, r'(?P<v>[\d.]+%) have an illustrator', float(ill)/100, pct(1), 'entities/report.md')
    C(DIRECTION, r'and (?P<v>[\d.]+%) have at least one Pokédex number', float(dex)/100, pct(1), 'entities/report.md')
    return claims


def check(claims):
    texts = {}
    out = []
    for c in claims:
        doc = c['doc']
        if doc not in texts:
            texts[doc] = norm(doc.read_text(encoding='utf8')) if doc.exists() else None
        text = texts[doc]
        expected = norm(c['fmt'](c['value']))
        stated, where = None, ''
        if text is None:
            status = 'document missing'
        elif c['kind'] == 'text':
            m = re.search(norm(c['pattern']), text)
            if m and m.groupdict().get('v') is not None:
                stated = m.group('v')
                where = 'line %d' % (text[:m.start()].count('\n') + 1)
            if stated and stated.endswith('.') and not expected.endswith('.'):
                stated = stated[:-1]
            status = 'not found' if stated is None else ('ok' if stated == expected else 'MISMATCH')
        else:
            # pattern is the first cell, optionally ' | ' and the start of the second cell to pick one table
            label, _, second = norm(c['pattern']).partition(' | ')
            for n, ln in enumerate(text.splitlines(), 1):
                if not ln.startswith('|'):
                    continue
                cells = [x.strip() for x in ln.strip().strip('|').split('|')]
                if cells[0] == label and (not second or (len(cells) > 1 and cells[1].startswith(second))):
                    if c['col'] < len(cells):
                        stated, where = cells[c['col']], 'line %d' % n
                    break
            status = 'not found' if stated is None else ('ok' if stated == expected else 'MISMATCH')
        out.append(dict(document=doc.name, where=where, claim=c['pattern'][:90], stated=stated or '',
                        archived=expected, status=status, note=c.get('note', '')))
    return out


NUMBER = re.compile(r'(?<![\w.])[-\u2212]?\$?\d[\d,]*(?:\.\d+)?%?')


def uncovered(results):
    """Numbers in each document that no claim checked. Dates, section numbers and years are ignored."""
    seen = {}
    for r in results:
        if r['stated']:
            seen.setdefault(r['document'], set()).update(norm(x) for x in re.findall(r'[-$\d.,%]+', r['stated']))
    out = []
    for doc in (PAPER, README, BRIEFING, DIRECTION):
        text = norm(doc.read_text(encoding='utf8'))
        for i, line in enumerate(text.splitlines(), 1):
            if line.startswith(('#', '![', '- ', '>')) and not re.search(r'\d[\d,]*\.\d|\d%|\$', line):
                continue
            for tok in NUMBER.findall(line):
                t = tok.rstrip('.,')
                bare = t.strip('$%-').replace(',', '')
                if not bare or re.fullmatch(r'(19|20)\d\d', bare) or (bare.isdigit() and int(bare) <= 31):
                    continue
                if t in seen.get(doc.name, set()):
                    continue
                out.append(dict(document=doc.name, line=i, number=t, context=line[:140]))
    return out


def main():
    results = check(build())
    write_csv(OUT/'claims.csv', results)
    rest = uncovered(results)
    write_csv(OUT/'claims-uncovered.csv', rest)
    bad = [r for r in results if r['status'] != 'ok']
    counts = {}
    for r in results:
        counts[r['document'], r['status']] = counts.get((r['document'], r['status']), 0) + 1
    summary = [dict(document=d, status=s, claims=n) for (d, s), n in sorted(counts.items())]
    text = ['# Numerical claims checked against archived outputs', '',
            f'{len(results)} registered claims; {len(results)-len(bad)} match the archived value after the '
            'document\'s own rounding. Each archived value comes from data/final, data/research/experiments, '
            'data/prospective/development or output/verification, which the earlier verification pass reproduced '
            'from saved predictions and SQLite.', '', md_table(summary), '',
            '## Claims that do not match or were not found', '', md_table(bad, ['document', 'where', 'claim', 'stated',
                                                                                'archived', 'status', 'note']), '',
            f'## Numbers no claim covers ({len(rest)})', '',
            'These are listed in claims-uncovered.csv for manual review. Most are counts and settings restated '
            'from tables that were checked, or numbers from external sources and design constants.', '']
    write_text(OUT/'claims.md', '\n'.join(text))
    print(f'{len(results)} claims, {len(bad)} not ok, {len(rest)} uncovered numbers')
    for r in bad:
        print(r['status'], r['document'], r['where'], r['claim'][:60], 'stated', r['stated'], 'archived', r['archived'])


if __name__ == '__main__':
    main()
