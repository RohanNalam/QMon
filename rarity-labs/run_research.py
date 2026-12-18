"""Monthly rolling-origin runs for the locked development period only."""
import os
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[key]='2'
import json
import sys
from pathlib import Path
from importlib.metadata import version
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from study_lock import ROOT,DEV,development,verify_seal
from financial import FEATURES
from network import EDGE
from check_design import refits,train_mask
from panel import HORIZONS,OUT,save_json
from download import digest,utc
from research_models import Fit,SEED,MIX,ROUNDS,ALL,matrix,combine,weights,calibrate,scale

SAMPLE=120
RESULT=ROOT/'experiments'


def sample_days(p,x,g):
    rng=np.random.default_rng(SEED)
    all_t,all_j,features=[],[],[]
    for t in range(60,len(p.dates)):
        eligible=np.flatnonzero(x[t,:,-1])
        j=rng.choice(eligible,min(len(eligible),SAMPLE),replace=False)
        if not len(j):
            continue
        all_t.append(np.full(len(j),t,dtype=int))
        all_j.append(j)
        features.append(matrix(p.prices,x,g,t,j))
    return np.concatenate(all_t),np.concatenate(all_j),np.vstack(features)


def experiment(p,x,g,sample,h):
    t,j,features=sample
    ok=t+h<len(p.dates)
    t,j,X=t[ok],j[ok],features[ok]
    y=np.log(p.prices[t+h,j]/p.prices[t,j])
    good=np.isfinite(y)
    t,X,y=t[good],X[good],y[good]
    records=[]
    def fit(cutoff,phase):
        allowed=train_mask(t,h,cutoff)
        assert t[allowed].max()+h<cutoff
        m=Fit(X[allowed],y[allowed],h)
        records.append(dict(phase=phase,forecast_from=p.dates[cutoff],training_rows=int(allowed.sum()),
                    last_origin=p.dates[t[allowed].max()],last_training_target=p.dates[t[allowed].max()+h],
                    ou_fraction=float(m.reversion)))
        return m
    tune=p.dates.index('2025-06-01')
    cal=p.dates.index('2025-10-01')
    choose=(t>=tune)&train_mask(t,h,cal)
    calibrating=(t>=cal)&train_mask(t,h,p.split)
    fit0=fit(tune,'weights')
    w=weights(fit0.predict(X[choose]),y[choose],t[choose])
    fit1=fit(cal,'calibration')
    radius=calibrate(combine(fit1.predict(X[calibrating]),w)['RHM'],y[calibrating],X[calibrating],h)
    print(utc(),'horizon',h,'weights',w,'radius',radius,flush=True)
    baseline=pq.ParquetFile(OUT/f'validation_{h}d.parquet')
    name=RESULT/f'walk_{h}d.parquet'
    tmp=name.with_suffix('.partial')
    writer=None
    scored=0
    try:
        for start,end in refits(p,h):
            model=fit(start,'validation')
            records[-1]['last_forecast']=p.dates[end-1]
            records[-1]['last_outcome']=p.dates[end-1+h]
            print(utc(),h,p.dates[start],p.dates[end-1],flush=True)
            for lo in range(start,end,8):
                batch=[]
                for i in range(lo,min(end,lo+8)):
                    keys=np.flatnonzero(x[i,:,-1])
                    raw=baseline.read_row_group(i-p.split)
                    if not np.array_equal(raw['variant_index'].to_numpy(),keys):
                        raise ValueError('Origin mismatch')
                    batch.append((i,keys,raw,matrix(p.prices,x,g,i,keys)))
                z=np.vstack([b[3] for b in batch])
                preds=combine(model.predict(z),w)
                width=radius*scale(z,h)
                offset=0
                for i,keys,raw,_ in batch:
                    stop=offset+len(keys)
                    s=slice(offset,stop)
                    values=dict(variant=keys.astype('i4'),price=raw['current_usd'],
                                actual=raw['actual_usd'],changes=raw['changes_30d'])
                    for k,v in preds.items():
                        values[k]=raw[k+'_log_return'] if k in ('Persistence','SMA7','Drift30','Market') else v[s]
                        if not np.isfinite(np.asarray(values[k])).all():
                            raise ValueError(k)
                    values['lower80']=preds['RHM'][s]-width[s]
                    values['upper80']=preds['RHM'][s]+width[s]
                    values['day']=np.full(len(keys),i,dtype='i2')
                    values['target_day']=np.full(len(keys),i+h,dtype='i2')
                    tab=pa.table(values)
                    if writer is None:
                        writer=pq.ParquetWriter(tmp,tab.schema,compression='zstd',compression_level=2,use_dictionary=True)
                    writer.write_table(tab)
                    scored+=len(keys)-tab['actual'].null_count
                    offset=stop
    finally:
        if writer:
            writer.close()
    if scored!=json.loads((ROOT/'preflight.json').read_bytes())['scored'][str(h)]:
        raise RuntimeError('Mismatch with validation population')
    tmp.replace(name)
    save_json(RESULT/f'walk_{h}d.json',dict(ended=utc(),seed=SEED,features=ALL,rounds=ROUNDS,
        samples_per_origin=SAMPLE,horizon=h,scored=scored,folds=records,weights=dict(zip(MIX,w.tolist())),
        calibration_n=int(calibrating.sum()),tune_n=int(choose.sum()),radius=radius,
        development=DEV.with_suffix('.sha256').read_text(),dataset=verify_seal()['design']['dataset'],
        forecast_sha=digest(name.read_bytes()),versions={k:version(k) for k in ('numpy','xgboost','lightgbm','scikit-learn','scipy','pyarrow')},
        code={k:digest(Path(k).read_bytes()) for k in ('run_research.py','research_models.py','financial.py',
                         'study_lock.py','check_design.py','network.py','events.json')}))
    print('Done',h,scored,flush=True)


def run(horizons):
    p=development()
    check=json.loads((ROOT/'preflight.json').read_bytes())
    if not check['matched_all_keys'] or check['features']!=digest(Path('financial.py').read_bytes()):
        raise ValueError('Run preflight')
    if json.loads((ROOT/'network.json').read_bytes())['events_sha256']!=digest(Path('events.json').read_bytes()):
        raise ValueError('Stale event features')
    RESULT.mkdir(exist_ok=True)
    x,g=np.load(FEATURES,mmap_mode='r'),np.load(EDGE,mmap_mode='r')
    sample=sample_days(p,x,g)
    for h in horizons:
        if h not in HORIZONS:
            raise ValueError(h)
        experiment(p,x,g,sample,h)


if __name__=='__main__':
    run(list(map(int,sys.argv[1:])) or [7,1,3,14,30])
