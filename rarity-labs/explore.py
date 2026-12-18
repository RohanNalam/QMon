"""Descriptive statistics use training dates only. No gap filling or price clipping."""
import numpy as np
from panel import HORIZONS, export_csv, save_json


def horizon_profile(prices, h):
    start, finish = prices[:-h], prices[h:]
    valid = np.isfinite(start) & np.isfinite(finish)
    delta = np.log(finish[valid] / start[valid])
    return dict(days=h, pairs=len(delta), unique_variants=int(valid.any(axis=0).sum()),
                missing_target=int(np.isfinite(start).sum() - len(delta)),
                flat=float(np.mean(delta == 0)), up=float(np.mean(delta > 0)),
                down=float(np.mean(delta < 0)), mean_absolute_log_return=float(np.mean(abs(delta))),
                log_return_p05=float(np.quantile(delta, .05)),
                log_return_p95=float(np.quantile(delta, .95)),
                absolute_log_return_p99=float(np.quantile(abs(delta), .99)))


def describe(panel, out):
    prices = panel.prices[:panel.split]
    observed = panel.quotes[:panel.split]
    valid = np.isfinite(prices)
    periods = [horizon_profile(prices, h) for h in HORIZONS]
    daily = []
    geometric = weighted = 100.
    streak = np.zeros(prices.shape[1], dtype=np.int32)
    longest = np.zeros_like(streak)
    for i, p in enumerate(prices):
        count = int(valid[i].sum())
        p10, p50, p90 = np.nanquantile(p, [.1, .5, .9])
        pairs = up = flat = down = 0
        movement = None
        if i:
            eligible = valid[i-1] & valid[i]
            today, yesterday = p[eligible], prices[i-1, eligible]
            pairs = len(today)
            if not pairs:
                raise ValueError('No adjacent observations for index')
            r = np.log(today / yesterday)
            movement = float(np.mean(r))
            geometric *= np.exp(movement)
            weighted *= today.sum() / yesterday.sum()
            up, flat, down = (int(v.sum()) for v in (r > 0, r == 0, r < 0))
            streak = np.where(eligible & (p == prices[i-1]), streak + 1, 0)
            np.maximum(streak, longest, out=longest)
        daily.append(dict(day=panel.dates[i], source_quotes=int(observed[i].sum()),
                          positive_market=count, price_p10=p10, median_usd=p50, price_p90=p90,
                          adjacent_pairs=pairs, up=up, flat=flat, down=down, mean_log_return=movement,
                          equal_geometric_index=geometric, price_weighted_index=weighted))
    export_csv(out/'training_daily.csv', daily)
    export_csv(out/'training_horizons.csv', periods)
    by_rarity = []
    for r in np.unique(panel.rarity[valid.any(axis=0)]):
        mask = panel.rarity == r
        sub = prices[:, mask]
        available = np.isfinite(sub)
        both = available[:-1] & available[1:]
        count = int(both.sum())
        by_rarity.append(dict(rarity=str(r), variants=int(available.any(axis=0).sum()),
                              positive_quotes=int(available.sum()), median_usd=float(np.nanmedian(sub)),
                              adjacent_pairs=count, flat_fraction=float((sub[:-1] == sub[1:]).sum()/count) if count else None))
    by_rarity.sort(key=lambda x: -x['positive_quotes'])
    export_csv(out/'training_rarity.csv', by_rarity)

    # Consecutive quoted days only. An unchanged run of seven means eight identical quotes.
    active = valid.any(axis=0)
    daily_pairs = valid[1:] & valid[:-1]
    adjacent_days = daily_pairs.sum(axis=0)
    at_least_90 = adjacent_days >= 90
    pos = prices[valid]
    stats = dict(start=daily[0]['day'], end=daily[-1]['day'], days=len(prices),
                 positive_quotes=len(pos), study_rows=int(observed.sum()),
                 products=len(np.unique(panel.product[active])), variants=int(active.sum()),
                 groups=len(np.unique(panel.group[active])),
                 initial_coverage=daily[0]['positive_market'], final_coverage=daily[-1]['positive_market'],
                 price_quantiles_usd={str(q): float(v) for q, v in
                     zip([.01,.1,.5,.9,.99], np.quantile(pos, [.01,.1,.5,.9,.99]))},
                 eligible_for_streak=int(at_least_90.sum()),
                 thirty_day_flat_run=int((at_least_90 & (longest >= 30)).sum()),
                 equal_index_end=float(geometric), weighted_index_end=float(weighted),
                 horizons=periods, rarity=by_rarity)
    save_json(out/'training_summary.json', stats)
    return stats, daily
