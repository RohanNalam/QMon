"""Run only after monitor.py or backfill.py passes the full study audit."""
import argparse
import json
import time

from download import utc
from history import DB
from panel import OUT, load
from explore import describe
from baselines import save_forecasts
from score import score_all
from figures import training, validation
from analysis_report import manifest, make_report


def wait_for_audit():
    start = time.monotonic()
    while time.monotonic()-start < 4*3600:
        path = DB.with_suffix('.audit.json')
        if path.exists():
            record = json.loads(path.read_text(encoding='utf8'))
            if record.get('full_validation_passed'):
                return
            if record['checked_dates'] == record['expected_days']:
                raise RuntimeError(record.get('errors'))
        time.sleep(20)
    raise TimeoutError('Full validation still pending. Check monitor.log before rerunning.')


def analyze():
    started = utc()
    print(started,'Checking audit and loading development data',flush=True)
    panel, audit = load()
    OUT.mkdir(parents=True, exist_ok=True)
    print(utc(),'Training-period summaries',flush=True)
    stats, dates = describe(panel,OUT)
    training(stats,dates,OUT)
    print(utc(),'Writing validation forecasts',flush=True)
    origins = save_forecasts(panel,OUT)
    print(utc(),'Scoring stored predictions',flush=True)
    metrics, daily, groups = score_all(panel,OUT,origins)
    validation(metrics,daily,OUT)
    make_report(OUT,audit,stats,metrics,groups,origins)
    manifest(OUT,audit,started)
    print(utc(),'Analysis complete',OUT/'report.md',flush=True)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--wait',action='store_true',help='Wait for the full audit to pass')
    if p.parse_args().wait:
        wait_for_audit()
    analyze()
