"""Read the audited panel, keeping the final test period out of development."""
import csv
import datetime as dt
import json
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

import numpy as np

from download import START, END, digest
from history import DB

VALIDATION = dt.date(2026, 1, 1)
TEST = dt.date(2026, 7, 1)
HORIZONS = (1, 3, 7, 14, 30)
OUT = Path('data/analysis')


def export_csv(path, rows):
    rows = iter(rows)
    first = next(rows)
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(first))
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(rows)


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False) + '\n', encoding='utf8')


def validate_audit(audit):
    n = (END - START).days + 1
    if (audit.get('full_validation_passed') is not True or audit.get('errors') != []
            or audit.get('checked_dates') != n or audit.get('committed_dates') != n
            or audit.get('failures') != [] or audit.get('integrity') != [['ok']]
            or audit.get('foreign_keys') != [] or audit.get('lost_pilot_rows') != 0):
        raise ValueError('Full study audit has not passed. Analysis blocked.')
    if (audit.get('database_modified_ns') != DB.stat().st_mtime_ns
            or audit.get('database_bytes') != DB.stat().st_size
            or audit.get('policy_sha256') != digest(Path('cohort.json').read_bytes())):
        raise ValueError('Study changed after the last full audit. Re-run quality and audit.')


@dataclass
class Panel:
    dates: list
    product: np.ndarray
    printing: np.ndarray
    rarity: np.ndarray
    group: np.ndarray
    prices: np.ndarray
    quotes: np.ndarray

    @property
    def split(self):
        return self.dates.index(VALIDATION.isoformat())


def load():
    audit = json.loads(DB.with_suffix('.audit.json').read_text(encoding='utf8'))
    validate_audit(audit)
    dates = [(START + dt.timedelta(days=i)).isoformat() for i in range((TEST - START).days)]
    with closing(sqlite3.connect('file:' + DB.as_posix() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA cache_size=-98304')
        db.execute('BEGIN')
        stamp, sha = db.execute('SELECT stamp,sha256 FROM catalog_build').fetchone()
        archives = db.execute('SELECT day,sha256 FROM archives ORDER BY day').fetchall()
        if digest(json.dumps([stamp, sha, archives]).encode()) != audit['dataset_sha256']:
            raise ValueError('Archive manifest no longer matches the audit')
        # An ID's presence in this array alone never enters a feature or a denominator.
        meta = db.execute("""SELECT v.product_id, v.printing, c.rarity, c.group_id
            FROM card_variants v JOIN cards c USING(product_id)
            WHERE v.eligible=1 AND v.first_seen<? ORDER BY 1,2""", (TEST.isoformat(),)).fetchall()
        product, printing, rarity, group = map(np.asarray, zip(*meta))
        col = {(p, v): j for j, (p, v, _, _) in enumerate(meta)}
        row = {day: i for i, day in enumerate(dates)}
        prices = np.full((len(dates), len(meta)), np.nan)
        quotes = np.zeros_like(prices, dtype=bool)
        for day, pid, pr, value in db.execute(
                'SELECT day,product_id,printing,market FROM study_prices WHERE day<?',
                (TEST.isoformat(),)):
            i, j = row[day], col[pid, pr]
            if quotes[i, j]:
                raise ValueError('Duplicate panel key')
            quotes[i, j] = True
            if value is not None and value > 0:
                prices[i, j] = value
    if np.any(np.isinf(prices)) or not quotes.any(axis=1).all():
        raise ValueError('Invalid panel coverage')
    return Panel(dates, product, printing, rarity, group, prices, quotes), audit
