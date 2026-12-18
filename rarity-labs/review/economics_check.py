"""Item 10: why RHM's simulated terminal value rises as the cost scenario gets worse.

The three Study A scenarios change five things at once: fees, spread, per-card shipping, the extra
holding delay and the minimum number of recent quote changes. The delay also sets the cycle length, so
the stress scenario trades in 11 cycles and the low scenario in 21. This module

1. replays economics.py exactly and checks every terminal value in data/final/simulation.csv;
2. varies costs with the schedule held fixed, and the schedule with costs held fixed;
3. measures what the ranked baskets actually bought (price level, share of capital deployed);
4. checks how much of the low-cost mean-reversion gain comes from a few extreme quote reversals.

The replay reads the archived test forecasts only. No model is refitted and nothing in Study A changes.
These are diagnostics of the simulation design, not new trading results.

    .venv\\Scripts\\python.exe -m review.economics_check
"""
import datetime as dt
import numpy as np
import pyarrow.parquet as pq
from .common import ROOT, OUT, FINAL, rows, table, write_csv, write_text, md_table

START = dt.date(2024, 2, 8)
CAPITAL = 1000.
SEED = 121726
SCENARIOS = {'low': (.05, .01, 1., 0, 1), 'central': (.10, .02, 1.5, 3, 4), 'stress': (.15, .05, 3., 7, 8)}


def load():
    prices = np.load(ROOT/'output/verification/panel.npy', mmap_mode='r')
    variants = rows(FINAL/'variants.csv')
    product = np.array([int(r['product_id']) for r in variants])
    file = pq.ParquetFile(FINAL/'test_7d.parquet')
    days = [file.read_row_group(k, columns=['day']).column(0)[0].as_py() for k in range(file.num_row_groups)]
    return prices, product, file, days


def simulate(data, policy, fee, spread, shipping, delay, min_changes, price_range=(1., 95.), skip_jumps=False):
    """Same rules as economics.run_economics; returns the summary and the executed positions."""
    prices, product, file, days = data
    n_days = prices.shape[0]
    period = 8 + delay
    cash, peak, drawdown, cycles = CAPITAL, CAPITAL, 0., 0
    trades = []
    for k in range(0, file.num_row_groups, period):
        raw = file.read_row_group(k)
        t = days[k]
        buy, sell = t+1, t+1+7+delay
        if sell >= n_days:
            break
        if policy == 'BuyHold':
            sell = n_days-1
        if policy == 'Immediate':
            sell = buy+1+delay
        cycles += 1
        now = raw['price'].to_numpy()
        mask = (now >= price_range[0]) & (now <= price_range[1]) & (raw['changes'].to_numpy() >= min_changes)
        n = raw.num_rows
        if policy == 'Cash':
            order = []
        else:
            if policy in ('Fixed', 'BuyHold', 'Immediate'):
                score = np.random.default_rng(SEED+int(raw['day'][0].as_py())).random(n)
            elif policy == 'Momentum':
                score = raw['Drift30'].to_numpy()
            else:
                score = raw['RHM' if policy == 'RHM_net' else policy].to_numpy()
            valid = mask
            if policy == 'RHM_net':
                valid = valid & (now*np.exp(score)*(1-spread)*(1-fee)-shipping > now*(1+spread))
            order = np.argsort(-np.where(valid, score, -np.inf), kind='stable')[:valid.sum()]
        seen, basket = set(), []
        variant = raw['variant'].to_numpy()
        for i in order:
            v = int(variant[int(i)])
            if product[v] in seen:
                continue
            basket.append(v)
            seen.add(product[v])
            if len(basket) == 10:
                break
        proceeds, limit = 0., min(100., cash/10.)
        for v in basket:
            entry = prices[buy, v]*(1+spread)
            if not np.isfinite(entry) or entry > limit or entry > cash:
                continue
            exit_quote = prices[sell, v]
            if skip_jumps and np.isfinite(exit_quote) and abs(np.log(prices[sell, v]/prices[buy, v])) > np.log(5):
                continue
            cash -= entry
            recovered = max(0., exit_quote*(1-spread)*(1-fee)-shipping) if np.isfinite(exit_quote) else 0.
            proceeds += recovered
            trades.append(dict(policy=policy, cycle=cycles, quote=float(prices[buy, v]), paid=float(entry),
                               recovered=float(recovered), gross_log=float(np.log(exit_quote/prices[buy, v]))
                               if np.isfinite(exit_quote) else np.nan))
        cash += proceeds
        peak = max(peak, cash)
        drawdown = max(drawdown, 1-cash/peak)
        if policy in ('BuyHold', 'Immediate'):
            break
    return dict(cycles=cycles, positions=len(trades), terminal=cash), trades


POLICIES = ('Cash', 'Fixed', 'Momentum', 'OU', 'LightGBM', 'XGB', 'XGB_full', 'RHM', 'RHM_net', 'BuyHold', 'Immediate')


def reproduce(data):
    saved = table(FINAL/'simulation.csv', 'scenario', 'policy')
    worst = 0.
    for sc, params in SCENARIOS.items():
        for pol in POLICIES:
            got = simulate(data, pol, *params)[0]
            want = saved[sc, pol]
            worst = max(worst, abs(got['terminal']-want['terminal_usd']))
            assert got['positions'] == want['positions'], (sc, pol, got, want)
    assert worst < 1e-6, worst
    return len(SCENARIOS)*len(POLICIES), worst


def main():
    data = load()
    n, worst = reproduce(data)
    print(f'Replayed {n} archived simulations; largest terminal difference ${worst:.2e}')
    focus = ('Fixed', 'OU', 'XGB', 'RHM')
    out = []
    # A. costs vary, schedule fixed at central (delay 3, 4 changes)
    for sc, (fee, spread, ship, _, _) in SCENARIOS.items():
        for pol in focus:
            r, _ = simulate(data, pol, fee, spread, ship, 3, 4)
            out.append(dict(design='A. costs vary, schedule central', scenario=sc, policy=pol, **r))
    # B. schedule varies, costs fixed at central
    for sc, (_, _, _, delay, changes) in SCENARIOS.items():
        for pol in focus:
            r, _ = simulate(data, pol, .10, .02, 1.5, delay, changes)
            out.append(dict(design='B. schedule varies, costs central', scenario=sc, policy=pol, **r))
    # C. no costs at all, central schedule: does the ranking have a gross edge?
    for pol in focus:
        r, _ = simulate(data, pol, 0., 0., 0., 3, 4)
        out.append(dict(design='C. no costs, central schedule', scenario='none', policy=pol, **r))
    # D. percentage costs only (no per-card shipping), central schedule
    for pol in focus:
        r, _ = simulate(data, pol, .10, .02, 0., 3, 4)
        out.append(dict(design='D. central fees, no shipping', scenario='central-no-ship', policy=pol, **r))
    # E. cards priced $10 to $95 only, central everything
    for pol in focus:
        r, _ = simulate(data, pol, .10, .02, 1.5, 3, 4, price_range=(10., 95.))
        out.append(dict(design='E. central, cards $10-$95 only', scenario='central', policy=pol, **r))
    for r in out:
        r['terminal'] = round(r['terminal'], 2)
        r['net_return'] = f"{100*(r['terminal']/CAPITAL-1):+.2f}%"
    write_csv(OUT/'economics-designs.csv', out)

    # What the ranked baskets bought, archived scenarios
    bought = []
    for sc, params in SCENARIOS.items():
        for pol in focus:
            summary, trades = simulate(data, pol, *params)
            paid = np.array([t['paid'] for t in trades])
            rec = np.array([t['recovered'] for t in trades])
            gross = np.array([t['gross_log'] for t in trades])
            per_cycle = paid.sum()/max(1, summary['cycles'])
            bought.append(dict(scenario=sc, policy=pol, cycles=summary['cycles'], positions=summary['positions'],
                               median_paid=f'${np.median(paid):.2f}', share_under_3=f'{100*np.mean(paid < 3):.0f}%',
                               mean_spent_per_cycle=f'${per_cycle:.2f}',
                               capital_deployed=f'{100*per_cycle/CAPITAL:.1f}%',
                               mean_gross_log_return=f'{np.nanmean(gross):+.4f}',
                               recovered_per_dollar=f'{rec.sum()/paid.sum():.3f}',
                               terminal=f"${summary['terminal']:,.2f}"))
    write_csv(OUT/'economics-baskets.csv', bought)

    # Low-cost mean reversion: concentration of the gain
    _, ou = simulate(data, 'OU', *SCENARIOS['low'])
    gains = sorted((t['recovered']-t['paid'] for t in ou), reverse=True)
    total = sum(gains)
    no_jump, _ = simulate(data, 'OU', *SCENARIOS['low'], skip_jumps=True)
    concentration = dict(total_gain=round(total, 2), top1=round(gains[0], 2), top3=round(sum(gains[:3]), 2),
                         positions=len(gains), terminal_without_fivefold_moves=round(no_jump['terminal'], 2))
    write_csv(OUT/'economics-ou-concentration.csv', [concentration])

    a = [r for r in out if r['design'].startswith('A.')]
    b = [r for r in out if r['design'].startswith('B.')]
    text = f"""# Economic simulation check (Study A, item 10)

**Replay.** All {n} archived simulations (3 scenarios x 11 policies) were replayed from the archived seven-day
test forecasts and the price panel. Every terminal balance and position count matched data/final/simulation.csv
(largest difference ${worst:.1e}). The arithmetic in economics.py is correct as written.

**Why RHM's terminal value rises from low to stress costs.** The scenarios are not a cost sensitivity: each one
also changes the holding delay (0, 3, 7 days), which sets the cycle length (8, 11, 15 days) and so the number of
cycles (21, 15, 11), and the activity filter (1, 4, 8 recent quote changes), which changes which cards can be
bought. Holding the schedule fixed and varying only costs, every policy's terminal value falls as costs rise
(design A). Holding costs fixed and varying only the schedule, RHM loses less with fewer cycles (design B).

{md_table(a, ['scenario', 'policy', 'cycles', 'positions', 'terminal', 'net_return'])}
{md_table(b, ['scenario', 'policy', 'cycles', 'positions', 'terminal', 'net_return'])}
**What the ranked baskets bought.** Ranking by predicted log return favours the cheapest eligible cards: RHM's
median purchase was about $1.7, so a fixed $1.00 to $3.00 shipping charge per card is 60% to 170% of the price.
Each cycle buys one copy of up to ten cards, so RHM deploys only about 2% to 3% of capital per cycle, and its
loss is roughly the shipping and fees on about 10 cheap cards per cycle. With fewer cycles there are fewer such
losses, which is why the stress run ends slightly higher.

{md_table(bought)}
**No costs at all (design C).** With zero fees, spread and shipping the ranked policies' result shows whether the
forecast ordering has any gross edge on these baskets:

{md_table([r for r in out if r['design'].startswith('C.')], ['policy', 'cycles', 'positions', 'terminal', 'net_return'])}
**Percentage costs only (design D) and cards from $10 (design E):**

{md_table([r for r in out if r['design'][:2] in ('D.', 'E.')], ['design', 'policy', 'positions', 'terminal', 'net_return'])}
**The low-cost mean-reversion gain.** Of OU's ${total:,.2f} net gain under low costs, the single best position
contributed ${gains[0]:,.2f} and the best three ${sum(gains[:3]):,.2f}. These are quote reversals such as a
$149 card quoted at $5 for about ten days and then at $752: the rule buys at a temporarily depressed reference
quote. A quote like that is unlikely to be executable. Skipping positions whose quote moved more than fivefold
leaves a terminal balance of ${no_jump['terminal']:,.2f} instead of $1,960.69. The central scenario's activity filter and delay remove most of these cases.

**Recommended wording.** Report the three scenarios as joint scenarios, not as a cost sensitivity; state that
the ranked baskets are dominated by cards under $3 where fixed shipping exceeds any forecastable move; state that
the low-cost OU result depends on a few extreme quote reversals. Any redesigned simulation (cost-only grid,
value-weighted positions, minimum price, executable-quote checks) is Study B and must be fixed before it is run
on new dates.
"""
    write_text(OUT/'economics.md', text)
    print(text[:3000])


if __name__ == '__main__':
    main()
