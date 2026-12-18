"""Append-only forward publication and daily maturity checks, entirely separate from v1."""
import datetime as dt
import csv,json,hashlib
from contextlib import closing
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from .core import ROOT,put,write_once,hashbytes,connect,utc,now,job

def latest(db):
    return db.execute("SELECT * FROM builds ORDER BY day DESC LIMIT 1").fetchone()
def ordinal(d):return (dt.date.fromisoformat(d)-dt.date(2024,2,8)).days
def add(day,h):return str(dt.date.fromisoformat(day)+dt.timedelta(days=int(h)))
def market(db):
    p=np.load('output/verification/panel.npy',mmap_mode='r')
    release=np.load('output/verification/release.npy')
    last=latest(db)
    if not last:raise RuntimeError('No live market build')
    data=np.full((ordinal(last['day'])+1,len(release)),np.nan)
    data[:len(p)]=p
    for day,i,price in db.execute('SELECT day,variant,price FROM observations'):
        t=ordinal(day)
        if t>=release[i]:data[t,i]=price
    return last,data
def encode(tab):
    stream=pa.BufferOutputStream()
    pq.write_table(tab,stream,compression='zstd')
    return stream.getvalue().to_pybytes()
def publish(db,build,version,info,frames,extra=None,sim=None):
    origin=build['day']
    prior=db.execute('SELECT run FROM releases WHERE origin=? AND model=? AND dataset=? AND info=?',
                     (origin,version,build['dataset'],info)).fetchone()
    if prior:return prior[0]
    stamp=utc()
    if stamp<build['observed'] or (dt.date.fromisoformat(stamp[:10])-dt.date.fromisoformat(origin)).days>2:
        raise ValueError('Stale or future market data. No forecast published.')
    run=hashbytes('|'.join([origin,stamp,version,build['dataset'],info]).encode())[:24]
    folder=ROOT/'runs'/run
    entries=[]
    with Path('data/final/variants.csv').open(encoding='utf8') as f: mapping=list(csv.DictReader(f))
    for h,values in frames:
        target=add(origin,h)
        if target<=stamp[:10]:continue
        v=np.asarray(values['variant'])
        assert len(v)>0 and len(np.unique(v))==len(v)
        for k in ('price','point'):
            assert np.all(np.isfinite(values[k])) and np.min(values[k])>0
        assert not db.execute('SELECT 1 FROM builds WHERE day=?',(target,)).fetchone()
        table=pa.table(dict(**values,product_id=[int(mapping[j]['product_id']) for j in v],
                            printing=[mapping[j]['printing'] for j in v]))
        b=encode(table)
        write_once(folder/f'{h}.parquet',b)
        entries.append(dict(h=int(h),target=target,n=len(v),sha=hashbytes(b)))
    if not entries:raise ValueError('No future targets')
    if sim is not None:
        b=encode(sim)
        write_once(folder/'simulations.parquet',b)
        extra=dict(extra or {},simulation_hash=hashbytes(b))
    record=dict(run=run,model=version,origin=origin,generated=stamp,provider_build=dict(build),
                info=info,frames=entries,extra=extra,forecast_recorded=utc())
    assert record['forecast_recorded'][:10]<min(r['target'] for r in entries)
    put(folder/'manifest.json',record)
    with db:db.execute('INSERT INTO releases VALUES(?,?,?,?,?,?,?)',(run,origin,stamp,version,build['dataset'],info,hashbytes((folder/'manifest.json').read_bytes())))
    print('Published',run,len(entries),'horizons',entries[0],flush=True)
    return run
def baseline(db):
    build,data=market(db)
    ok=np.flatnonzero(np.isfinite(data[-31:]).all(0))
    p=data[-1,ok]
    return publish(db,build,'Persistence/1','quotes',((h,dict(variant=ok,price=p,point=p)) for h in range(1,31)))
def evaluate(db):
    with job(db,'maturity') as log:
        completed=0
        for rec in db.execute('SELECT * FROM releases ORDER BY generated'):
            folder=ROOT/'runs'/rec['run']
            assert hashbytes((folder/'manifest.json').read_bytes())==rec['manifest']
            manifest=json.loads((folder/'manifest.json').read_bytes())
            for row in manifest['frames']:
                h,t=row['h'],row['target']
                if db.execute('SELECT 1 FROM outcomes WHERE run=? AND h=?',(rec['run'],h)).fetchone():continue
                market_row=db.execute('SELECT * FROM builds WHERE day=?',(t,)).fetchone()
                if not market_row:continue
                if not manifest['forecast_recorded'][:10]<t or market_row['observed']<=manifest['forecast_recorded']:raise ValueError('Late origin')
                quotes={v:q for v,q in db.execute('SELECT variant,price FROM observations WHERE day=?',(t,))}
                path=folder/f'{h}.parquet'
                assert hashbytes(path.read_bytes())==row['sha']
                tab=pq.read_table(path)
                y=np.array([quotes.get(v,np.nan) for v in tab['variant'].to_pylist()])
                good=np.isfinite(y)
                if not good.any():continue
                y=y[good]; col=lambda k:tab[k].to_numpy()[good]
                base=col('price');pred=col('point')
                err=abs(pred-y);ae=abs(np.log(pred/y));ref=abs(np.log(base/y)).mean()
                metrics=dict(n=len(y),missing=int((~good).sum()),mae=err.mean(),log_mae=ae.mean(),rmse=np.sqrt(np.mean(err**2)),
                            mape=(err/y).mean(),within5=(err/y<=.05+1e-12).mean(),within10=(err/y<=.1+1e-12).mean(),
                            direction=(np.sign(pred-base)==np.sign(y-base)).mean(),skill=1-ae.mean()/ref if ref else None,
                            outcome_build=market_row['dataset'])
                if 'q10' in tab.column_names:
                    metrics.update(coverage=((col('q10')<=y)&(y<=col('q90'))).mean(),width=(col('q90')-col('q10')).mean())
                with db:db.execute('INSERT INTO outcomes VALUES(?,?,?,?,?)',(rec['run'],h,t,utc(),json.dumps(metrics,allow_nan=False)))
                completed+=1
        log.append(str(completed)+' newly scored horizons')
if __name__=='__main__':
    with closing(connect()) as db:
        with job(db,'persistence'): baseline(db)
        evaluate(db)
