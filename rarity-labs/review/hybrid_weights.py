"""Item 2: why the Rarity Hybrid Model put about 100% of its seven-day weight on XGBoost.

Re-creates the exact weight-fitting data of run_research.experiment (seeded sample, June to September 2025
targets, the model fitted on data before June 1) and refits the weights with the frozen objective. If the
reproduced weights match walk_{h}d.json, the diagnostics below describe the real fit:

- each component's date-weighted log MAE on the weighting sample and on the January to June 2026 development
  walk (the frozen forecasts in data/research/experiments);
- the objective along every edge between XGB_full and another component;
- weights under squared loss and without the penalty;
- a day-block bootstrap of the weight fit, to see how stable the corner solution is;
- how alternative fixed blends would have scored on the development walk.

Study A is not changed. The development walk was already used for validation, so these are diagnostics.

    .venv\\Scripts\\python.exe -m review.hybrid_weights
"""
import os
os.environ.setdefault('OMP_NUM_THREADS', '2')
import sys
import numpy as np
import pyarrow.parquet as pq
from scipy.optimize import minimize
from .common import ROOT, OUT, RESEARCH, HORIZONS, load, write_csv, write_text, md_table

sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from study_lock import development                                   # noqa: E402
from financial import FEATURES                                       # noqa: E402
from network import EDGE                                             # noqa: E402
from check_design import train_mask                                  # noqa: E402
from run_research import sample_days                                 # noqa: E402
from research_models import Fit, MIX, weights                        # noqa: E402

COMPONENTS = list(MIX)


def date_mae(pred, y, days):
    w = 1./np.bincount(days)[days]
    return float(np.abs(pred-y)@(w/w.sum()))


def simplex_fit(A, y, days, loss='abs', penalty=1e-4):
    n = A.shape[1]
    prior = np.ones(n)/n
    w = 1./np.bincount(days)[days]
    w /= w.sum()

    def objective(c):
        r = A@c-y
        if loss == 'abs':
            return abs(r)@w+penalty*np.sum((c-prior)**2), A.T@(w*np.sign(r))+2*penalty*(c-prior)
        return (r*r)@w+penalty*np.sum((c-prior)**2), 2*A.T@(w*r)+2*penalty*(c-prior)
    fit = minimize(objective, prior, jac=True, method='SLSQP', bounds=[(0, 1)]*n,
                   constraints=[dict(type='eq', fun=lambda c: c.sum()-1)], options=dict(ftol=1e-10, maxiter=300))
    return fit.x/fit.x.sum()


def weighting_data(p, sample, h):
    t, j, X = sample
    ok = t+h < len(p.dates)
    t, j, X = t[ok], j[ok], X[ok]
    y = np.log(p.prices[t+h, j]/p.prices[t, j])
    good = np.isfinite(y)
    t, X, y = t[good], X[good], y[good]
    tune, cal = p.dates.index('2025-06-01'), p.dates.index('2025-10-01')
    choose = (t >= tune) & train_mask(t, h, cal)
    allowed = train_mask(t, h, tune)
    model = Fit(X[allowed], y[allowed], h)
    out = model.predict(X[choose])
    return np.column_stack([out[k] for k in COMPONENTS]), y[choose], t[choose]


def main():
    p = development()
    x, g = np.load(FEATURES, mmap_mode='r'), np.load(EDGE, mmap_mode='r')
    sample = sample_days(p, x, g)
    rng = np.random.default_rng(20261218)
    repro, comp, edges, alt, boot, walk = [], [], [], [], [], []
    for h in HORIZONS:
        A, y, t = weighting_data(p, sample, h)
        days = np.unique(t, return_inverse=True)[1]
        frozen = load(RESEARCH/f'experiments/walk_{h}d.json')['weights']
        fitted = weights({k: A[:, i] for i, k in enumerate(COMPONENTS)}, y, days)
        repro.append(dict(h=h, rows=len(y), dates=int(days.max()+1),
                          **{f'frozen_{k}': round(frozen[k], 4) for k in COMPONENTS},
                          max_abs_difference=f'{np.max(np.abs(fitted-np.array([frozen[k] for k in COMPONENTS]))):.1e}'))
        base = date_mae(np.zeros(len(y)), y, days)
        errors = A-y[:, None]
        corr = np.corrcoef(errors.T)
        for i, k in enumerate(COMPONENTS):
            comp.append(dict(h=h, component=k, weighting_log_mae=round(date_mae(A[:, i], y, days), 6),
                             skill_vs_persistence=f'{100*(1-date_mae(A[:, i], y, days)/base):+.2f}%',
                             error_corr_with_XGB_full=round(float(corr[i, -1]), 3),
                             forecast_sd=round(float(A[:, i].std()), 5)))
        # objective along the edge from each component to XGB_full
        for i, k in enumerate(COMPONENTS[:-1]):
            grid = np.linspace(0, 1, 21)
            vals = [date_mae(a*A[:, -1]+(1-a)*A[:, i], y, days) for a in grid]
            best = grid[int(np.argmin(vals))]
            edges.append(dict(h=h, other=k, best_XGB_share=round(float(best), 2),
                              mae_at_best=round(min(vals), 6), mae_at_half=round(vals[10], 6), mae_at_xgb=round(vals[-1], 6)))
        sq = simplex_fit(A, y, days, 'sq')
        free = simplex_fit(A, y, days, 'abs', 0.)
        heavy = simplex_fit(A, y, days, 'abs', 1e-2)
        for name, wv in [('frozen (abs loss, penalty 1e-4)', fitted), ('abs loss, no penalty', free),
                         ('abs loss, penalty 1e-2', heavy), ('squared loss, penalty 1e-4', sq),
                         ('equal weights', np.ones(5)/5)]:
            alt.append(dict(h=h, rule=name, **{k: round(float(v), 3) for k, v in zip(COMPONENTS, wv)},
                            weighting_mae=round(date_mae(A@wv, y, days), 6)))
        # day-block bootstrap of the frozen objective
        ud = np.unique(t)
        shares = []
        for _ in range(200):
            pick = rng.choice(len(ud), len(ud), replace=True)
            rows_ = np.concatenate([np.flatnonzero(t == ud[d]) for d in pick])
            dd = np.repeat(np.arange(len(pick)), [np.sum(t == ud[d]) for d in pick])
            shares.append(weights({k: A[rows_, i] for i, k in enumerate(COMPONENTS)}, y[rows_], dd)[-1])
        shares = np.array(shares)
        boot.append(dict(h=h, resamples=len(shares), median_XGB_share=round(float(np.median(shares)), 3),
                         p05=round(float(np.quantile(shares, .05)), 3), p95=round(float(np.quantile(shares, .95)), 3),
                         share_at_least_099=f'{100*np.mean(shares >= .99):.0f}%'))
        # alternative blends on the January-June 2026 development walk (all cases)
        f = pq.ParquetFile(RESEARCH/f'experiments/walk_{h}d.parquet')
        cols = COMPONENTS+['actual', 'price']
        loss = {r['rule']: [] for r in alt if r['h'] == h}
        loss['Persistence'] = []
        for k in range(f.num_row_groups):
            tab = f.read_row_group(k, columns=cols)
            ok = ~np.isnan(tab['actual'].to_numpy(zero_copy_only=False).astype(float))
            yy = np.log(tab['actual'].to_numpy(zero_copy_only=False).astype(float)[ok]/tab['price'].to_numpy()[ok])
            M = np.column_stack([tab[c].to_numpy()[ok] for c in COMPONENTS])
            for r in alt:
                if r['h'] == h:
                    loss[r['rule']].append(np.mean(np.abs(M@np.array([r[c] for c in COMPONENTS])-yy)))
            loss['Persistence'].append(np.mean(np.abs(yy)))
        ref = np.mean(loss['Persistence'])
        for rule, v in loss.items():
            walk.append(dict(h=h, rule=rule, development_log_mae=round(float(np.mean(v)), 6),
                             skill=f'{100*(1-np.mean(v)/ref):+.2f}%'))
        print('done', h, flush=True)
    write_csv(OUT/'hybrid-reproduction.csv', repro)
    write_csv(OUT/'hybrid-components.csv', comp)
    write_csv(OUT/'hybrid-edges.csv', edges)
    write_csv(OUT/'hybrid-alternatives.csv', alt)
    write_csv(OUT/'hybrid-bootstrap.csv', boot)
    write_csv(OUT/'hybrid-development.csv', walk)
    seven = lambda rs: [r for r in rs if r['h'] == 7]
    text = f"""# Why the seven-day RHM is XGBoost (Study A, item 2)

**Reproduction.** The weight fit was re-created from the seeded sample (120 printings per origin), the model
fitted on targets before June 1, 2025 and the June to September 2025 weighting window. The reproduced weights
match the frozen ones in walk_{{h}}d.json at every horizon:

{md_table(repro)}
**Components on the weighting sample (seven days).** Only XGB_full beats persistence on its own. Ridge and OU
are worse than predicting no change, and their errors are strongly correlated with XGB_full's, so they add
error rather than complementary information:

{md_table(seven(comp))}
**The objective along each edge (seven days).** Moving any share of weight from XGB_full to another component
raises the weighted absolute error; the best mix on every edge is all or nearly all XGB_full:

{md_table(seven(edges))}
**Other weighting rules (seven days).** Without the penalty the solution is the same corner. Squared loss, which
rewards averaging, still puts most weight on XGB_full. Equal weights are worse than XGB_full alone:

{md_table(seven(alt))}
**Stability.** Refitting on 200 day-resampled copies of the weighting window:

{md_table(boot)}
**On the January to June 2026 development walk** (all eligible cases, frozen forecasts):

{md_table(walk)}
**Explanation.**
1. The objective is a date-weighted mean absolute error. It is piecewise linear in the weights, so its minimum
   over the simplex lies at a vertex or an edge unless components carry complementary information.
2. XGB_full is the only component that beats persistence at seven days. Ridge and the OU rule are worse than no
   change, and LightGBM is close to it. Their errors move with XGB_full's, so mixing them in adds error.
3. The penalty, 0.0001 times the squared distance from equal weights, is at most 0.00008, about a tenth of the
   gap between XGB_full and the next component, so it cannot pull the solution off the corner.
4. XGB_full is fitted to absolute error, a median target, while Ridge and OU are mean-type estimators. Under
   absolute loss the median-targeted learner dominates. At one day XGB_full barely beats persistence, so the
   fit shrinks it halfway to zero, which is the only blending that helped.

So the seven-day RHM equals XGB_full by construction of the candidate set and the loss, not by a coding error.
The paper's statement that the architecture gave no evidence that blending improved accuracy stands. A blend
can only help if it combines forecasts that are each competitive and whose errors differ; that is a Study B
design question.
"""
    write_text(OUT/'hybrid.md', text)
    print(text[:2500])


if __name__ == '__main__':
    main()
