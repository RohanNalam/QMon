"""Item 4: does each card-relationship layer add forecasting value on its own? (development, exploratory)

Baseline: a direct absolute-loss tree (the v2 tree settings) on price and metadata inputs only (F + META). Each
configuration adds one relation layer: the peer mean of other printings' seven-day log returns ending at t-1,
over printings that share the relation, excluding every finish of the card's own product.

  name, set, rarity, volatility band, correlation   from the v2 development tensor (prospective/features.py)
  species, illustrator, generation                  built here from the automatically validated TCGdex links
  species_shuffled, illustrator_shuffled            the same layers with labels permuted across products
                                                    within rarity and price band (group sizes kept)

Every configuration uses the same seeded training sample, monthly refits in January to June 2026, purged
targets (t + h before the refit date) and the same evaluation cases (every printing with 31 consecutive
quotes). Differences against the baseline get a 14-day moving-block bootstrap interval and an exact sign-flip
test on 14-day block sums, Holm-adjusted across layers. The January to June 2026 period has been examined
before, so these results rank hypotheses for a prospective test; they are not confirmatory.

    .venv\\Scripts\\python.exe -m study_b.layers
"""
import os
os.environ.setdefault('OMP_NUM_THREADS', '2')
import sys
import csv
import datetime as dt
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from prospective.features import development, groups_mean, build_index, COLUMNS, PRICE, META   # noqa: E402
from prospective.learning import sampling, tree                                                # noqa: E402
from review.common import OUT, write_csv, write_text, md_table                                  # noqa: E402
from study_b.entities import validate                                                          # noqa: E402
from study_b.stats import block_stats                                                         # noqa: E402

FIRST, END = 693, 874
HORIZONS = (7, 30)
BASE = PRICE+META
TENSOR = {'name': 'name', 'set': 'set', 'rarity': 'rarity_neighbors', 'volatility': 'vol_neighbors',
          'correlation': 'corr'}
NEW = ('species', 'illustrator', 'generation', 'species_shuffled', 'illustrator_shuffled')


def labels(dev):
    with (ROOT/'data/final/variants.csv').open(encoding='utf8') as f:
        rows = list(csv.DictReader(f))[:dev.prices.shape[1]]
    table, counts = validate()
    product = np.array([int(r['product_id']) for r in rows])
    rarity = build_index(np.array([r['rarity'] for r in rows]))
    out = {}
    for key, field in [('species', 'species'), ('illustrator', 'artist'), ('generation', 'generation')]:
        names = np.array([table.get(int(p), {}).get(field, '') for p in product])
        out[key] = np.where(names != '', build_index(names), -1)
    return out, product, rarity, counts


def shuffled(keys, product, rarity, price, rng):
    """Permute each product's label among products in the same rarity and price band."""
    out = np.full(len(keys), -1)
    band = rarity*5+np.digitize(np.nan_to_num(price), [1, 5, 25, 100])
    first = {}
    for i, p in enumerate(product):
        first.setdefault(p, i)
    reps = np.array(sorted(first.values()))
    labelled = reps[keys[reps] >= 0]
    mapping = {}
    for b in np.unique(band[labelled]):
        members = labelled[band[labelled] == b]
        perm = rng.permutation(members)
        for a, c in zip(members, perm):
            mapping[product[a]] = keys[c]
    for i, p in enumerate(product):
        out[i] = mapping.get(p, -1)
    return out


def layer_features(dev, keys, product, rarity):
    """Peer mean of seven-day returns ending at t-1, all days, for the new layers. float32 [days, printings]."""
    p = dev.prices
    n, m = p.shape
    pid = build_index(product)
    rng = np.random.default_rng(20261218)
    feats = {k: np.zeros((n, m), dtype='f4') for k in NEW}
    perm = {}
    for t in range(60, n):
        if t % 30 == 0 or not perm:
            perm = {'species_shuffled': shuffled(keys['species'], product, rarity, p[t-1], rng),
                    'illustrator_shuffled': shuffled(keys['illustrator'], product, rarity, p[t-1], rng)}
        ret = np.log(p[t-1]/p[t-8])
        valid = np.isfinite(p[t-1])
        for k in NEW:
            lab = keys[k] if k in keys else perm[k]
            feats[k][t] = np.nan_to_num(groups_mean(lab, pid, ret, valid))
    return feats


def design(x, feats, t, v, cols):
    base = [COLUMNS.index(c) for c in BASE]
    parts = [np.asarray(x[t, v][:, base], dtype='f4')]
    for c in cols:
        if c in TENSOR:
            parts.append(np.asarray(x[t, v][:, COLUMNS.index(TENSOR[c])], dtype='f4')[:, None])
        else:
            parts.append(feats[c][t, v][:, None])
    return np.hstack(parts)


CONFIGS = {'baseline': [], **{k: [k] for k in list(TENSOR)+list(NEW)},
           'all real layers': list(TENSOR)+['species', 'illustrator', 'generation']}


def main():
    dev = development()
    p = dev.prices
    x = np.load(ROOT/'data/prospective/development/features.npy', mmap_mode='r')
    keys, product, rarity, counts = labels(dev)
    feats = layer_features(dev, keys, product, rarity)
    coverage = {k: f'{100*np.mean(keys[k] >= 0):.1f}%' for k in keys}
    select = sampling(p)
    results, contrasts = [], []
    for h in HORIZONS:
        t_all, v_all = select
        ok = t_all+h < len(p)
        t_all, v_all = t_all[ok], v_all[ok]
        y_all = np.log(p[t_all+h, v_all]/p[t_all, v_all])
        good = np.isfinite(y_all)
        t_all, v_all, y_all = t_all[good], v_all[good], y_all[good]
        Z = {name: design(x, feats, t_all, v_all, cols) for name, cols in CONFIGS.items()}
        daily = {name: [] for name in CONFIGS}
        daily['persistence'] = []
        month, models = '', {}
        for t in range(FIRST, END-h):
            m = str(dt.date(2024, 2, 8)+dt.timedelta(days=t))[:7]
            if m != month:
                train = t_all+h < t
                models = {name: tree().fit(Z[name][train], y_all[train]) for name in CONFIGS}
                month = m
                print('fit', h, m, int(train.sum()), flush=True)
            v = np.flatnonzero(np.isfinite(p[t-30:t+1]).all(0))
            truth = np.log(p[t+h, v]/p[t, v])
            ok = np.isfinite(truth)
            v, truth = v[ok], truth[ok]
            tt = np.full(len(v), t)
            for name, cols in CONFIGS.items():
                daily[name].append(np.mean(np.abs(models[name].predict(design(x, feats, tt, v, cols))-truth)))
            daily['persistence'].append(np.mean(np.abs(truth)))
        ref = np.mean(daily['persistence'])
        base = np.array(daily['baseline'])
        rows_ = []
        for name in CONFIGS:
            loss = np.array(daily[name])
            r = dict(h=h, configuration=name, origins=len(loss), log_mae=round(float(loss.mean()), 6),
                     skill=f'{100*(1-loss.mean()/ref):+.2f}%')
            if name != 'baseline':
                lo, hi, pv = block_stats(loss-base)
                r.update(difference_vs_baseline=f'{(loss-base).mean():+.2e}', ci95=f'[{lo:+.1e}, {hi:+.1e}]',
                         better_days=int(((loss-base) < 0).sum()), p_block=pv)
            rows_.append(r)
        tested = [r for r in rows_ if 'p_block' in r]
        peak = 0.
        for i, r in enumerate(sorted(tested, key=lambda r: r['p_block'])):
            peak = max(peak, min(1., r['p_block']*(len(tested)-i)))
            r['p_holm'] = round(peak, 4)
        for r in tested:
            r['p_block'] = round(r['p_block'], 4)
        results += rows_
        write_csv(OUT/'study-b-layers.csv', results)
    by = lambda h: [r for r in results if r['h'] == h]
    cols = ['configuration', 'log_mae', 'skill', 'difference_vs_baseline', 'ci95', 'better_days', 'p_holm']
    text = f"""# Relationship layers, one at a time (Study B, item 4, development)

Validated entity links (study_b/entities.py): {counts['validated']:,} of {counts['linked']:,} linked products pass
the automatic checks; {counts['with species']:,} have a species, {counts['with artist']:,} an illustrator and
{counts['with generation']:,} a single generation. Printings with a label: species {coverage['species']},
illustrator {coverage['illustrator']}, generation {coverage['generation']}. These links have not had the manual
review that approved_entities.json requires, so the live model does not use them.

Baseline = direct tree on price and metadata inputs. Each row adds one layer. Negative differences favour the
layer. Intervals: 14-day moving blocks, 5,000 draws. p_holm: exact sign-flip test on 14-day block sums,
Holm-adjusted across the {len(CONFIGS)-1} added configurations at each horizon.

**Seven days**

{md_table(by(7), cols)}
**Thirty days**

{md_table(by(30), cols)}
"""
    write_text(OUT/'study-b-layers.md', text)
    print(text)


if __name__ == '__main__':
    main()
