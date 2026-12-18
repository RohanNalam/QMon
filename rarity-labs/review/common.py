"""Shared readers for archived Study A and v2 development outputs. Read-only."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/'output/review'
FINAL = ROOT/'data/final'
RESEARCH = ROOT/'data/research'
DEV = ROOT/'data/prospective/development'
HORIZONS = (1, 3, 7, 14, 30)


def rows(path):
    with Path(path).open(encoding='utf8', newline='') as f:
        return list(csv.DictReader(f))


def table(path, *keys):
    """Index a CSV by one or more columns; numeric cells become floats."""
    out = {}
    for r in rows(path):
        k = tuple(r[c] for c in keys)
        out[k if len(k) > 1 else k[0]] = {c: num(v) for c, v in r.items()}
    return out


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def write_csv(path, records):
    records = list(records)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = []
    for r in records:
        keys += [k for k in r if k not in keys]
    with path.open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(records)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf8')


def md_table(records, columns=None):
    records = list(records)
    if not records:
        return '_No rows._\n'
    columns = columns or list(records[0])
    lines = ['| ' + ' | '.join(columns) + ' |', '|' + '|'.join('---' for _ in columns) + '|']
    for r in records:
        lines.append('| ' + ' | '.join(str(r.get(c, '')) for c in columns) + ' |')
    return '\n'.join(lines) + '\n'
