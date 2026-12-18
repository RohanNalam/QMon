"""Item 3: why residual-learning RHM v2 trailed direct learning in development (January to June 2026).

v2 forecasts q + f(x), where q = 0.5 ridge + 0.5 mean-reversion anchor and f is an absolute-loss tree fitted
to out-of-fold residuals y - q. Direct learning fits the same tree, with the same inputs and settings, to y.
This module re-runs both on the development period with prospective.learning's own functions (unchanged) and
adds controlled variants, each changing one thing:

  direct          tree on y                                  (learning.py 'full_direct')
  v2              tree on y - q_oof, forecast q + f          (learning.py 'v2', the published architecture)
  v2_rounds_x3    v2 with three times the boosting rounds    (can the tree undo the anchor with more capacity?)
  anchor_feature  tree on y with q as an extra input         (stacking as a feature, not an offset)
  lambda_k        tree on y - k q_oof, forecast k q + f      (the shrinkage grid planned in extensions/README.md)

Every variant sees the same training rows, refit dates and evaluation cases. Scores are split into cases whose
quote was unchanged at the target and cases that moved. The development period was already used to compare
v1 and v2, so nothing here is a confirmatory result; it explains the existing one.

    .venv\\Scripts\\python.exe -m review.residual_v2
"""
import os
os.environ.setdefault('OMP_NUM_THREADS', '2')
import sys
import datetime as dt
import numpy as np
from .common import ROOT, OUT, DEV, table, write_csv, write_text, md_table

sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from prospective.learning import (sampling, training, Anchor, FEATURES, project, COLUMNS, tree)   # noqa: E402
from prospective.features import development                                                  # noqa: E402
from xgboost import XGBRegressor                                                               # noqa: E402

FIRST, END = 693, 874            # 2026-01-01 .. 2026-06-30 in the development panel
HORIZONS = (1, 7, 30)
LAMBDAS = (0., .25, .5, 1.)


def bigger_tree():
    m = tree()
    m.set_params(n_estimators=108)
    return m


def fit_month(sample, h, cutoff):
    t, v, x, y, oof, cut = sample
    mask = (t+h < cutoff) & np.isfinite(oof)
    z, d, o = x[mask], y[mask], oof[mask]
    anchor = Anchor(z, d)
    keys = FEATURES['full_direct']
    models = {'direct': tree().fit(project(z, keys), d),
              'v2_rounds_x3': bigger_tree().fit(project(z, keys), d-o),
              'anchor_feature': tree().fit(np.column_stack([project(z, keys), o]), d)}
    for k in LAMBDAS[1:]:
        models[f'lambda_{k:g}'] = tree().fit(project(z, keys), d-k*o)
    return anchor, models


def forecast(fit, data):
    anchor, models = fit
    keys = FEATURES['full_direct']
    q = anchor(data)[2]
    z = project(data, keys)
    out = {'anchor_only': q, 'direct': models['direct'].predict(z).astype(float),
           'v2': models['lambda_1'].predict(z)+q, 'v2_rounds_x3': models['v2_rounds_x3'].predict(z)+q,
           'anchor_feature': models['anchor_feature'].predict(np.column_stack([z, q])).astype(float)}
    for k in LAMBDAS[1:]:
        out[f'lambda_{k:g}'] = models[f'lambda_{k:g}'].predict(z)+k*q
    out['lambda_0'] = out['direct']
    return out


def main():
    dev = development()
    p = dev.prices
    x = np.load(DEV/'features.npy', mmap_mode='r')
    select = sampling(p)
    published = table(DEV/'summary.csv', 'h', 'model')
    rows_, diag = [], []
    for h in HORIZONS:
        sample = training(p, x, h, select)
        loss = {}
        split = {}
        month, fit = '', None
        for t in range(FIRST, END-h):
            m = str(dt.date(2024, 2, 8)+dt.timedelta(days=t))[:7]
            if m != month:
                fit, month = fit_month(sample, h, t), m
                print('fit', h, m, flush=True)
            v = np.flatnonzero(np.isfinite(p[t-30:t+1]).all(0))
            truth = np.log(p[t+h, v]/p[t, v])
            ok = np.isfinite(truth)
            v, truth = v[ok], truth[ok]
            pred = forecast(fit, np.array(x[t, v]))
            pred['persistence'] = np.zeros(len(v))
            flat = np.abs(truth) < 1e-12
            for k, z in pred.items():
                e = np.abs(z-truth)
                loss.setdefault(k, []).append(e.mean())
                split.setdefault(k, []).append((e[flat].sum(), flat.sum(), e[~flat].sum(), (~flat).sum(),
                                                np.abs(z[flat]).mean() if flat.any() else 0.))
        ref = np.mean(loss['persistence'])
        for k, v in loss.items():
            s = np.array(split[k])
            rows_.append(dict(h=h, model=k, origins=len(v), log_mae=round(float(np.mean(v)), 6),
                              skill=f'{100*(1-np.mean(v)/ref):+.2f}%',
                              mae_unchanged=round(float(s[:, 0].sum()/s[:, 1].sum()), 6),
                              mae_moved=round(float(s[:, 2].sum()/s[:, 3].sum()), 6),
                              mean_abs_forecast_when_unchanged=round(float(np.mean(s[:, 4])), 5)))
        diag.append(dict(h=h, unchanged_share=f'{100*sum(x[1] for x in split["direct"])/sum(x[1]+x[3] for x in split["direct"]):.1f}%',
                         published_v2=f"{100*published[str(h), 'v2']['skill']:+.2f}%",
                         published_direct=f"{100*published[str(h), 'full_direct']['skill']:+.2f}%",
                         published_anchor=f"{100*published[str(h), 'quant']['skill']:+.2f}%"))
        write_csv(OUT/'residual-v2.csv', rows_)
    by = lambda h: [r for r in rows_ if r['h'] == h]
    text = f"""# Why residual RHM v2 trailed direct learning (Study B diagnostic, item 3)

Re-run on the development period (January to June 2026) with prospective.learning's own sampling, out-of-fold
anchors, tree settings and monthly refits. The re-run's v2 and direct scores should equal the published
development summary (data/prospective/development/summary.csv):

{md_table(diag)}
""" + ''.join(f"""
**{h}-day horizon**

{md_table(by(h), ['model', 'log_mae', 'skill', 'mae_unchanged', 'mae_moved', 'mean_abs_forecast_when_unchanged'])}""" for h in HORIZONS) + """
**What the variants show.**
1. The anchor on its own is worse than predicting no change at 1 and 7 days (-7.6% and -4.0%) and better at 30
   days (+3.2%). Its ridge half is a mean-type estimate and its mean-reversion half extrapolates the gap to the
   30-day mean, so it moves every forecast away from zero, while many quotes do not change at all.
2. Residual learning starts every forecast at the anchor and shrinks toward it. With absolute loss, 36 rounds,
   learning rate 0.08 and a minimum leaf weight of 80, the tree cannot fully cancel the anchor card by card. On
   quotes that end up unchanged, v2's forecasts stay away from zero (mean_abs_forecast_when_unchanged is five
   times direct learning's at seven days), and that error is what separates the two.
3. On quotes that move, v2 is slightly better than direct learning at every horizon (mae_moved). Which design
   wins therefore depends on the share of unchanged outcomes: 62.5% at one day, 31.3% at seven and 11.2% at
   thirty. That is why v2 loses badly at one day, trails at seven and nearly ties at thirty.
4. Direct learning starts at zero (base_score 0), the persistence forecast, so its default is the right answer
   for a sticky quote and it moves only when the inputs justify it.
5. Each change toward direct learning helps at 1 and 7 days: shrinking the anchor (lambda 0.5, 0.25, 0) or
   giving it to the tree as an input instead of an offset (anchor_feature, within 0.13 points of direct at seven
   days). Tripling the rounds recovers much of the gap at seven days and is the best variant at thirty days
   (+8.09%), which says the residual tree was also capacity-limited.

So the architecture underperformed because its anchor was a poor starting point for sticky reference quotes and
the residual tree was too small to undo it, not because residual learning is wrong in general. A residual design
needs an anchor that is competitive with persistence under the scored loss, or a way to fall back to zero for
quotes that rarely change. The variants were compared on development data that had already been seen, so any
choice among them is a hypothesis: it must be fixed in advance and tested on new prospective dates.
"""
    write_text(OUT/'residual-v2.md', text)
    print(text[:4000])


if __name__ == '__main__':
    main()
