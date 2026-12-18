import csv, json, datetime as dt, sqlite3, hashlib
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq

A=Path('data/final')
V=Path('data/research/experiments')
O=Path('output/verification')
O.mkdir(exist_ok=True,parents=True)
H=[1,3,7,14,30]
def read(p):
    return json.loads(Path(p).read_bytes())
def rows(p):
    with Path(p).open(encoding='utf8') as f: return list(csv.DictReader(f))
def write(p,items):
    data=list(items)
    if not data: raise ValueError(p)
    with Path(p).open('w',newline='',encoding='utf8') as f:
        c=csv.DictWriter(f,fieldnames=list(data[0]))
        c.writeheader()
        c.writerows(data)
def save(p,d):
    Path(p).write_text(json.dumps(d,indent=2,default=lambda x:x.item(),allow_nan=False),encoding='utf8')
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def connect():
    return sqlite3.connect('file:data/history.sqlite?mode=ro',uri=True)
def check():
    receipt=read(A/'completed.json')
    plan=read('confirmatory.lock.json')['plan']
    assert receipt['lock']==sha('confirmatory.lock.json') and receipt['scores']==sha(A/'results.csv')
    assert plan['validation_scores']==sha(V/'validation.csv')
    for name,digest in plan['code'].items():assert sha(name)==digest,name
    assert read('study.lock.json')['design']['dataset']==read('data/history.audit.json')['dataset_sha256']
    return plan
def date(t):
    return str(dt.date(2024,2,8)+dt.timedelta(days=int(t)))
def mdtable(records,fields=None):
    r=list(records)
    keys=list(r[0]) if not fields else fields
    return '| '+' | '.join(keys)+' |\n|'+'---|'*len(keys)+'\n'+'\n'.join('| '+' | '.join(str(row[k]) for k in keys)+' |' for row in r)
variants=rows(A/'variants.csv')
ids={(int(r['product_id']),r['printing']):i for i,r in enumerate(variants)}
assert len(ids)==len(variants) and all(int(r['variant'])==i for i,r in enumerate(variants))
