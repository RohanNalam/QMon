"""Four direct benchmarks, computed strictly from dated information at each origin."""
from dataclasses import dataclass

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from panel import HORIZONS, export_csv

MODELS = ('Persistence', 'SMA7', 'Drift30', 'Market')
BETA_DAYS = 60
DRIFT_DAYS = 30
EPS = 1e-12


def other_market(r, product_index):
    """Equal-weighted mean log change among other products' available variants."""
    good = np.isfinite(r)
    n = np.bincount(product_index[good], minlength=product_index.max()+1)
    total = np.bincount(product_index[good], weights=r[good], minlength=len(n))
    denom = good.sum() - n[product_index]
    return np.divide(total.sum()-total[product_index], denom,
                     out=np.full_like(r, np.nan), where=denom > 0)


def market_history(prices, product):
    _, ids = np.unique(product, return_inverse=True)
    changes = np.log(prices[1:] / prices[:-1])
    return changes, np.stack([other_market(r, ids) for r in changes])


@dataclass
class Forecast:
    eligible: np.ndarray
    sma: np.ndarray
    drift: np.ndarray
    market: np.ndarray
    changes: np.ndarray
    beta_obs: np.ndarray

    def returns(self, horizon):
        return np.stack([np.zeros_like(self.drift), self.sma,
                         self.drift*horizon, self.market*horizon])


def estimate(prices, changes, peers):
    """Use only arrays ending on the forecast origin. Beta uses up to 60 paired days."""
    if len(changes) != len(prices)-1 or changes.shape != peers.shape or len(changes) < DRIFT_DAYS:
        raise ValueError('Mismatched history or insufficient dates')
    y, x = changes[-BETA_DAYS:], peers[-BETA_DAYS:]
    good = np.isfinite(y) & np.isfinite(x)
    n = good.sum(axis=0)
    x = np.where(good, x, 0.)
    y = np.where(good, y, 0.)
    centered = np.where(good, x - x.sum(axis=0)/np.maximum(n, 1), 0.)
    variance = (centered**2).sum(axis=0)
    beta = np.divide((centered*y).sum(axis=0), variance,
                     out=np.zeros_like(variance), where=variance > 1e-20)
    drift = np.mean(changes[-DRIFT_DAYS:], axis=0)
    market = beta*np.mean(peers[-DRIFT_DAYS:], axis=0)
    sma = np.log(prices[-7:].mean(axis=0)/prices[-1])
    sma[abs(sma)<EPS] = 0.
    eligible = np.isfinite(drift) & np.isfinite(market) & (n >= DRIFT_DAYS)
    count = (np.abs(changes[-DRIFT_DAYS:]) > EPS).sum(axis=0)
    return Forecast(eligible, sma, drift, market, count, n)


def origin_features(panel):
    start = panel.split - BETA_DAYS
    if start < 0:
        raise ValueError('Need at least 60 calendar days before validation')
    changes, peers = market_history(panel.prices[start:], panel.product)
    for i in range(panel.split, len(panel.dates)-1):
        k = i - start
        yield i, estimate(panel.prices[i-BETA_DAYS:i+1],
                          changes[k-BETA_DAYS:k], peers[k-BETA_DAYS:k])


def save_forecasts(panel, out):
    """Persist all matched forecasts, including those with unavailable outcomes."""
    folds = []
    writers = {}
    try:
        for i, features in origin_features(panel):
            p = panel.prices[i]
            usable = features.eligible
            keys = np.flatnonzero(usable)
            if not keys.size:
                raise ValueError(f'No eligible variants on {panel.dates[i]}')
            for h in HORIZONS:
                if i+h >= len(panel.dates):
                    continue
                future = panel.prices[i+h]
                scored = usable & np.isfinite(future)
                excluded = np.isfinite(p) & ~usable
                cold = excluded & np.isfinite(future)
                preds = features.returns(h)[:,keys]
                if not np.isfinite(preds).all():
                    raise ValueError('Nonfinite prediction')
                columns = dict(origin=pa.array([panel.dates[i]]*len(keys)),
                               target=pa.array([panel.dates[i+h]]*len(keys)),
                               variant_index=keys.astype(np.int32), product_id=panel.product[keys],
                               printing=pa.array(panel.printing[keys].tolist()),
                               current_usd=p[keys], actual_usd=pa.array(future[keys], mask=~np.isfinite(future[keys])),
                               changes_30d=features.changes[keys].astype(np.int8),
                               beta_observations=features.beta_obs[keys].astype(np.int8))
                for name, pred in zip(MODELS, preds):
                    columns[name+'_log_return'] = pred
                table = pa.table(columns)
                if h not in writers:
                    writers[h] = pq.ParquetWriter(out/f'validation_{h}d.parquet', table.schema,
                                                  compression='zstd', use_dictionary=True)
                writers[h].write_table(table)
                folds.append(dict(horizon=h, origin=panel.dates[i], target=panel.dates[i+h],
                                  earliest_input=panel.dates[i-BETA_DAYS], latest_input=panel.dates[i],
                                  positive_current=int(np.isfinite(p).sum()),
                                  excluded_history=int(excluded.sum()), forecasts=len(keys),
                                  unavailable_target=int(usable.sum()-scored.sum()), scored=int(scored.sum()),
                                  excluded_scored=int(cold.sum()),
                                  excluded_persistence_mae=float(np.mean(abs(np.log(future[cold]/p[cold])))) if cold.any() else None))
    finally:
        for writer in writers.values():
            writer.close()
    export_csv(out/'origins.csv', folds)
    return folds
