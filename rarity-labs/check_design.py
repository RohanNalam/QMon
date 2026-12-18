"""Preflight. Refuse any shift in eligibility, targets, or timing."""
import csv
from dataclasses import replace
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
from study_lock import ROOT, development
from financial import FEATURES, NAMES, finance
from panel import OUT,HORIZONS,save_json
from download import digest,utc


def train_mask(origin, h, cutoff):
    return np.asarray(origin)+h < cutoff


def refits(p,h):
    # Refit before the first forecast of each month and purge immature labels.
    start=p.split
    while start+h<len(p.dates):
        end=start+1
        while end+h<len(p.dates) and p.dates[end][:7]==p.dates[start][:7]:
            end+=1
        yield start,end
        start=end


def check():
    p=development()
    x=np.load(FEATURES,mmap_mode='r')
    with (ROOT/'market_indices.csv').open() as f:
        index=list(csv.DictReader(f))
    with (OUT/'training_daily.csv').open() as f:
        old=list(csv.DictReader(f))
    assert len(old)==p.split
    for a,b in zip(index,old):
        assert a['day']==b['day']
        np.testing.assert_allclose([float(a['geometric']),float(a['price_weighted'])],
                                   [float(b['equal_geometric_index']),float(b['price_weighted_index'])],rtol=1e-10)
    tiny=replace(p,prices=p.prices[:105,:150].copy(),product=p.product[:150],dates=p.dates[:105])
    orig,d=finance(tiny)
    tiny.prices[94:]=1e6
    alt,e=finance(tiny)
    np.testing.assert_array_equal(orig[:94],alt[:94])
    assert d[:94]==e[:94]
    counts={}
    for h in HORIZONS:
        file=OUT/f'validation_{h}d.parquet'
        par=pq.ParquetFile(file)
        n=0
        valid=[]
        for start,end in refits(p,h):
            origins=np.arange(start)
            train=origins[train_mask(origins,h,start)]
            assert train[-1]+h==start-1
            valid.extend(range(start,end))
        assert valid==list(range(p.split,len(p.dates)-h))
        assert par.num_row_groups==len(valid)
        for k,t in enumerate(valid):
            tab=par.read_row_group(k,columns=['variant_index','actual_usd','current_usd','Market_log_return','origin','target'])
            ids=np.flatnonzero(x[t,:,-1])
            np.testing.assert_array_equal(ids,tab['variant_index'].to_numpy())
            assert tab['origin'][0].as_py()==p.dates[t] and tab['target'][0].as_py()==p.dates[t+h]
            np.testing.assert_array_equal(tab['current_usd'].to_numpy(),p.prices[t,ids])
            np.testing.assert_array_equal(tab['actual_usd'].to_numpy(),p.prices[t+h,ids])
            pred=x[t,ids,NAMES.index('beta60')]*x[t,ids,NAMES.index('market30')]*h/30.
            np.testing.assert_allclose(pred,tab['Market_log_return'].to_numpy(),rtol=1e-5,atol=1e-6)
            n+=len(ids)-tab['actual_usd'].null_count
        counts[h]=n
        print(h,n,flush=True)
    report=dict(as_of=utc(),last_input=p.dates[-1],scored=counts,
                market_index_days=len(old),matched_all_keys=True,strict_purge=True,
                prefix_invariance=True,features=digest(Path('financial.py').read_bytes()))
    save_json(ROOT/'preflight.json',report)
    print(report)


if __name__=='__main__':
    check()
