"""Item 11: how long a prospective test must run, from the variability Study A actually observed.

For a paired comparison of two forecasters scored on the same daily cases, the daily loss difference is
autocorrelated, so the unit of evidence is a block of days. Using Study A's test (July to December 2026), this
computes the standard deviation of block means of the daily difference for several contrasts, then the
number of days a two-sided test at 5% needs for 80% power to detect a difference of the observed size and of
half that size:

    blocks = ((1.96 + 0.84) * sd_block / effect) ** 2,   days = block length * blocks

Blocks are 14 days at the 1- and 7-day horizons and 30 days at the 30-day horizon, so overlapping 30-day
targets do not make blocks look independent. Two floors apply on top of the power calculation: an exact
sign-flip test on k blocks cannot give p below 2/2^k, so k must reach 6 blocks for one test at 5% and 9 blocks
for twelve Holm-adjusted tests; and the last forecast needs h more days before it can be scored.

These are planning numbers. They assume the next period is as variable as the last one.

    .venv\\Scripts\\python.exe -m study_b.milestones
"""
import csv
import math
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))
from review.common import OUT, write_csv, write_text, md_table      # noqa: E402

FLOOR = {1: 6, 12: 9}    # blocks needed so that 2/2^k <= 0.05/m
Z = 1.96+0.8416
CONTRASTS = [('XGB_full', 'Persistence'), ('RHM', 'Persistence'), ('RHM', 'RHM_no_graph'), ('XGB_full', 'Ridge'),
             ('XGB_events', 'XGB'), ('Drift30', 'Persistence')]


def needed(diff, block):
    n = len(diff)//block*block
    blocks = diff[:n].reshape(-1, block).mean(1)
    sd = blocks.std(ddof=1)
    out = {}
    for label, effect in [('observed', abs(diff.mean())), ('half', abs(diff.mean())/2)]:
        out[label] = math.ceil(block*(Z*sd/effect)**2) if effect > 0 and sd > 0 else None
    return sd, out


def main():
    with (ROOT/'data/final/daily.csv').open(encoding='utf8') as f:
        rows = list(csv.DictReader(f))
    result = []
    for h in ('1', '7', '30'):
        part = [r for r in rows if r['horizon'] == h]
        for a, b in CONTRASTS:
            d = np.array([float(r[a])-float(r[b]) for r in part])
            ref = np.mean([float(r['Persistence']) for r in part])
            block = 30 if h == '30' else 14
            sd, need = needed(d, block)
            floor = block*FLOOR[12]
            plan = lambda v: '' if v is None else (f'{max(v, floor)+int(h)}' if v < 20000 else 'not practical')
            result.append(dict(h=int(h), contrast=f'{a} - {b}', mean_difference=f'{d.mean():+.2e}',
                               in_skill_points=f'{-100*d.mean()/ref:+.2f}', block_days=block, sd_block=f'{sd:.2e}',
                               power_days_observed=need['observed'], power_days_half=need['half'],
                               plan_days_observed=plan(need['observed']), plan_days_half=plan(need['half'])))
    write_csv(OUT/'milestones-power.csv', result)
    text = f"""# How long a prospective test needs to run (Study B, item 11)

Daily loss differences from the Study A test (July to December 2026), in blocks of block_days.
power_days_observed: days of new data needed for 80% power at a two-sided 5% level if the true difference
equals the one Study A observed; power_days_half: if it is half as large. plan_days: the larger of that and the Holm floor (9 blocks), plus h days for the last
targets to mature. Skill points: the difference as a share of persistence error. A blank means the two models
gave identical forecasts on every day.

{md_table(result)}
"""
    write_text(OUT/'milestones.md', text)
    print(text)


if __name__ == '__main__':
    main()
