"""Score stored validation forecasts on identical outcomes with daily pairing."""
import numpy as np
import pyarrow.parquet as pq
from baselines import EPS, MODELS
from panel import HORIZONS, export_csv, save_json

SEED = 7142026
REPLICATES = 5000


def direction(r):
    return np.where(np.abs(r) <= EPS, 0, np.sign(r))


def block_interval(diff, block, seed=SEED):
    """Paired moving-block resampling of calendar days, retaining all variants."""
    n = len(diff)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n-block+1, (REPLICATES, (n+block-1)//block))
    indices = (starts[:, :, None]+np.arange(block)).reshape(REPLICATES, -1)[:, :n]
    draws = diff[indices].mean(axis=1)
    return np.quantile(draws, [.025, .975]).tolist()


def average_by_day(value, days):
    counts = np.bincount(days)
    if (counts==0).any():
        raise ValueError('An origin has no scored forecasts')
    return np.bincount(days, weights=value)/counts


def grouped(kind, labels, ids, truth, errors, usd_errors):
    counts = np.bincount(ids, minlength=len(labels))
    flat = np.bincount(ids, weights=(truth==0).astype(float), minlength=len(labels))
    by_r = [np.bincount(ids, weights=e, minlength=len(labels)) for e in errors]
    by_d = [np.bincount(ids, weights=e, minlength=len(labels)) for e in usd_errors]
    for i in np.flatnonzero(counts):
        row = dict(group=kind, category=str(labels[i]), pairs=int(counts[i]), flat=flat[i]/counts[i])
        for j, name in enumerate(MODELS):
            row[name+'_mae'] = by_r[j][i]/counts[i]
            row[name+'_usd_mae'] = by_d[j][i]/counts[i]
        yield row


def score_all(panel, out, folds):
    results, daily, subgroups, quantiles = [], [], [], []
    for h in HORIZONS:
        selected = [r for r in folds if r['horizon']==h]
        table = pq.read_table(out/f'validation_{h}d.parquet',
                              columns=['variant_index','current_usd','actual_usd','changes_30d']+
                                      [name+'_log_return' for name in MODELS])
        def col(key):
            return table[key].to_numpy()
        sizes = [r['forecasts'] for r in selected]
        ok = np.isfinite(col('actual_usd'))
        days = np.repeat(np.arange(len(sizes)), sizes)[ok]
        if not np.array_equal(np.bincount(days), [r['scored'] for r in selected]):
            raise ValueError('Stored forecast and realized outcome counts differ')
        variant = col('variant_index')[ok]
        pid, product = np.unique(panel.product[variant], return_inverse=True)
        now = col('current_usd')[ok]
        future = col('actual_usd')[ok]
        truth = np.log(future / now)
        moving = truth!=0
        ydir = direction(truth)
        per_day = []
        errors, usd_errors = [], []
        for name in MODELS:
            pred = col(name+'_log_return')[ok]
            usd_pred = now*np.exp(pred)
            if not np.isfinite(usd_pred).all():
                raise ValueError('Invalid reconstructed dollar price')
            residual = pred-truth
            usd_residual = usd_pred-future
            ae, dollar = abs(residual), abs(usd_residual)
            errors.append(ae)
            usd_errors.append(dollar)
            per_day.append(average_by_day(ae, days))
            mae = float(per_day[-1].mean())
            d = per_day[-1]-per_day[0]
            hit = direction(pred)==ydir
            row = dict(model=name, horizon=h, pairs=len(now), origins=len(selected),
                       products=len(pid), variants=len(np.unique(variant)),
                       first_origin=selected[0]['origin'], last_origin=selected[-1]['origin'],
                       last_target=selected[-1]['target'],
                       unavailable_target=sum(r['unavailable_target'] for r in selected),
                       excluded_history=sum(r['excluded_history'] for r in selected),
                       flat=float(np.mean(~moving)), log_mae=mae,
                       skill=1-mae/float(per_day[0].mean()), difference=float(d.mean()),
                       log_mae_per_product=float(average_by_day(ae,product).mean()),
                       usd_mae_per_product=float(average_by_day(dollar,product).mean()),
                       log_rmse=float(np.sqrt(average_by_day(residual**2,days).mean())),
                       usd_mae=float(average_by_day(dollar,days).mean()),
                       usd_rmse=float(np.sqrt(average_by_day(usd_residual**2,days).mean())),
                       usd_median_ae=float(np.median(dollar)),
                       smape=float(average_by_day(2*dollar/(usd_pred+future),days).mean()),
                       direction=float(hit.mean()),
                       direction_when_moving=float(hit[moving].mean()) if moving.any() else None)
            if h==7:
                row.update(ci14=block_interval(d,14),ci28=block_interval(d,28))
            results.append(row)
            q = [.01, .05, .25, .5, .75, .95, .99]
            for prob, r, u in zip(q, np.quantile(residual,q), np.quantile(usd_residual,q)):
                quantiles.append(dict(model=name,horizon=h,quantile=prob,log_error=r,usd_error=u))
        for i, origin in enumerate(selected):
            daily.append(dict(horizon=h, origin=origin['origin'], target=origin['target'],
                              scored=origin['scored'], **{m:e[i] for m,e in zip(MODELS, per_day)}))
        if h==7:
            def add(group, labels, ids):
                subgroups.extend(grouped(group,labels,ids,truth,errors,usd_errors))
            add('price_usd', ['under 1','1 to <5','5 to <25','25 to <100','100 and above'],
                np.digitize(now,[1,5,25,100]))
            add('price_changes_30d', ['0','1 to 3','4 to 10','11 or more'],
                np.digitize(col('changes_30d')[ok],[1,4,11]))
            for kind, values in [('rarity',panel.rarity),('group_id',panel.group)]:
                labels, index = np.unique(values,return_inverse=True)
                add(kind,labels,index[variant])
            months, month = np.unique([x['origin'][:7] for x in selected],return_inverse=True)
            add('origin_month',months,month[days])
        del table, errors, usd_errors
    save_json(out/'metrics.json', results)
    export_csv(out/'metrics.csv', [{k:v for k,v in row.items() if not k.startswith('ci')} for row in results])
    export_csv(out/'daily_errors.csv', daily)
    export_csv(out/'subgroups_7d.csv', subgroups)
    export_csv(out/'residual_quantiles.csv', quantiles)
    return results, daily, subgroups
