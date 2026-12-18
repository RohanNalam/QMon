"""Create the local analysis report and a reproducible run manifest."""
from importlib.metadata import version
import platform
import shutil
from pathlib import Path
import subprocess
from baselines import MODELS
from download import utc, digest
from panel import HORIZONS, save_json
from score import REPLICATES, SEED


def manifest(out, audit, start):
    git = subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True) if shutil.which('git') else None
    code = {p.name:digest(p.read_bytes()) for p in sorted(Path('.').glob('*.py'))}
    config = dict(dataset=audit['dataset_sha256'], cohort=audit['policy_sha256'],
                  git_commit=git.stdout.strip() if git and git.returncode==0 else None,
                  python=platform.python_version(), code_sha256=code,
                  versions={k:version(k) for k in ('numpy','pyarrow','matplotlib','py7zr')},
                  started_utc=start, finished_utc=utc(), model_version='1.0',
                  models=list(MODELS), horizons=list(HORIZONS), primary_horizon=7,
                  lookbacks_days=dict(sma=7,drift=30,beta_max=60,beta_min=30,market_drift=30),
                  features=['prices through forecast origin','other-product daily mean log return'],
                  train=['2024-02-08','2025-12-31'],validation=['2026-01-01','2026-06-30'],
                  reserved_test=['2026-07-01','2026-12-16'], bootstrap_seed=SEED,
                  bootstrap_replicates=REPLICATES, block_lengths=[14,28],
                  artifacts={p.name:digest(p.read_bytes()) for p in sorted(out.iterdir())
                             if p.is_file() and p.name!='run.json'})
    save_json(out/'run.json',config)


def make_report(out, audit, stats, metrics, groups, folds):
    seven = [r for r in metrics if r['horizon']==7]
    ref = seven[0]
    best = min(seven,key=lambda r:r['log_mae'])
    primary = [r for r in folds if r['horizon']==7]
    excluded = sum(f['excluded_scored'] for f in primary)
    p = stats['price_quantiles_usd']
    diff = ('The unchanged-price forecast had the smallest mean absolute log-return error.'
            if best is ref else f"{best['model']} reduced the mean absolute log-return error by {best['skill']:.2%} relative to persistence.")
    lines = []
    def line(s=''):
        lines.append(s)
    line('# Pokémon card prices and four forecasting benchmarks\n')
    line(f"**Seven-day validation.** {diff} The comparison covers {ref['pairs']:,} "
         f"printing-date pairs across {ref['origins']} forecast dates and {ref['variants']:,} printings. "
         "The July 1–December 16, 2026 test window remains reserved for later model comparison.\n")
    line('## From the archive to the analysis sample\n')
    line(f"The full audit passed for {audit['checked_dates']:,} daily archives from February 8, 2024 through December 16, 2026. "
         f"The importer matched {audit['archive_prices']:,} quotes and kept {audit['unmatched']:,} unmatched keys separate. "
         f"The configured collectible and release-date filters retained {audit['study_rows']:,} rows before removing missing or zero prices. "
         "The daily pilot snapshot is excluded from analysis, so overlapping prices are counted once.\n")
    line('## Training-period observations\n')
    line(f"From {stats['start']} through {stats['end']}, {stats['positive_quotes']:,} positive market "
         f"quotes covered {stats['products']:,} products, {stats['variants']:,} printings and {stats['groups']:,} groups. "
         f"Daily coverage went from {stats['initial_coverage']:,} to {stats['final_coverage']:,} printings. "
         f"The median quoted price was ${p['0.5']:,.2f}. The 10th and 90th percentiles were "
         f"${p['0.1']:,.2f} and ${p['0.9']:,.2f}. Each available printing-day contributes one quote.\n")
    line('![Daily coverage and percentage unchanged by horizon](coverage.png)\n')
    line('| Gap | Observed pairs | Same price | Higher | Lower | Missing future price |')
    line('|---:|---:|---:|---:|---:|---:|')
    for r in stats['horizons']:
        line(f"| {r['days']}d | {r['pairs']:,} | {r['flat']:.2%} | {r['up']:.2%} | {r['down']:.2%} | {r['missing_target']:,} |")
    line(f"\nOf {stats['eligible_for_streak']:,} printings with at least 90 observed adjacent pairs, "
         f"{stats['thirty_day_flat_run']:,} had at least 30 consecutive daily transitions without a price change. "
         "An unchanged reference price may reflect infrequent updates. Transaction volume is unknown.\n")
    line('## Walk-forward validation\n')
    line('The forecast origin is the end of each observed archive day. All four models receive the same eligible printings and dates. '
         'Forecasts require 30 consecutive daily returns and at least 30 paired market observations. Only targets that mature '
         'by June 30 enter validation. No unobserved prices are carried forward.\n')
    line('| Horizon | Last origin | Scored pairs | No target | Persistence | SMA7 | Drift30 | Market |')
    line('|---:|---|---:|---:|---:|---:|---:|---:|')
    for h in HORIZONS:
        rows = [r for r in metrics if r['horizon']==h]
        r = rows[0]
        line(f"| {h}d | {r['last_origin']} | {r['pairs']:,} | {r['unavailable_target']:,} | "+
             ' | '.join(f"{x['log_mae']:.5f}" for x in rows)+' |')
    line('\nEach model column shows mean absolute log-return error. We average within each date, then give all dates equal weight. Lower is better.\n')
    line('![Validation errors by horizon and date](forecast_errors.png)\n')
    line('### Seven-day outcomes\n')
    line('| Model | Skill vs persistence | Dollar MAE | Dollar RMSE | Log RMSE | Direction | Direction on moves |')
    line('|---|---:|---:|---:|---:|---:|---:|')
    for r in seven:
        line(f"| {r['model']} | {r['skill']:+.2%} | ${r['usd_mae']:.3f} | ${r['usd_rmse']:.3f} | {r['log_rmse']:.5f} | "
             f"{r['direction']:.2%} | {r['direction_when_moving']:.2%} |")
    line(f"\nPrices were flat for {ref['flat']:.2%} of scored seven-day pairs. Direction uses down, flat and up with "
         "absolute log returns up to 10⁻¹² treated as flat. Directional scores count pairs equally. A flat prediction misses all actual moves. "
         "Skill is one minus the ratio of each model’s log MAE to persistence log MAE.\n")
    line(f"History requirements excluded {ref['excluded_history']:,} positive origin quotes before matching targets. "
         f"{excluded:,} of these had a positive seven-day outcome. ")
    if excluded:
        cold = sum((f['excluded_persistence_mae'] or 0)*f['excluded_scored'] for f in primary)/excluded
        line(f"Persistence alone had a pooled log MAE of {cold:.5f} on that separate short or interrupted history sample.\n")
    line('### Does recent quote activity matter?\n')
    line('| Changes over prior 30 days | Pairs | Flat outcomes | Persistence | SMA7 | Drift30 | Market |')
    line('|---|---:|---:|---:|---:|---:|---:|')
    for r in groups:
        if r['group']=='price_changes_30d':
            line(f"| {r['category']} | {r['pairs']:,} | {r['flat']:.2%} | "+
                 ' | '.join(f"{r[m+'_mae']:.5f}" for m in MODELS)+' |')
    line('\nSubgroup errors weight pairs equally. The groups use only prior quote changes. They do not measure actual liquidity.\n')
    line('### Uncertainty in seven-day differences\n')
    line('| Model minus persistence | Log MAE difference | 95% interval, 14-day blocks | 95% interval, 28-day blocks |')
    line('|---|---:|---:|---:|')
    for r in seven[1:]:
        line(f"| {r['model']} | {r['difference']:+.6f} | [{r['ci14'][0]:+.6f}, {r['ci14'][1]:+.6f}] | "
             f"[{r['ci28'][0]:+.6f}, {r['ci28'][1]:+.6f}] |")
    line('\nNegative differences favor the alternative. Each of 5,000 moving-block resamples preserves the paired daily errors '
         'across all printings and the order within each sampled block. These are exploratory percentile intervals without '
         'multiple-comparison adjustment. The short validation window limits the number of independent blocks.\n')
    line('## Forecast rules and limitations\n')
    line('- **Persistence** keeps the origin price unchanged.')
    line('- **SMA7** uses the arithmetic mean of the most recent seven daily prices, including the origin.')
    line('- **Drift30** multiplies the mean of 30 daily log returns by the horizon.')
    line('- **Market** multiplies the horizon by the last 30 days’ mean market log return and the printing’s fitted slope. '
         'The slope comes from a regression with an intercept on up to 60 paired days. Only the slope enters the forecast. '
         'Each daily benchmark averages available adjacent log returns equally across printings, excluding all finishes of '
         'the focal product. A market with zero variance receives a slope of zero.\n')
    line('All windows update daily. The log-return forecasts convert back to prices by exponentiation. '
         'Missing outcomes stay unscored in the saved files. The current catalog can omit older products, '
         'and set publication dates approximate release dates. The cohort is retrospective. '
         'Market reference prices cannot establish executable sale prices or profitability. No trading strategy is evaluated.\n')
    line('## Reproducibility\n')
    line('See [run manifest](run.json), [forecast dates](origins.csv), [metrics](metrics.json), '
         '[subgroup estimates](subgroups_7d.csv), [daily training data](training_daily.csv), '
         '[rarity breakdown](training_rarity.csv) and [full audit](../history.audit.json).')
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
