"""Read saved validation forecasts. Never opens a test outcome."""
import json
from pathlib import Path
import datetime as dt
import numpy as np
import pyarrow.parquet as pq
from panel import OUT,HORIZONS,VALIDATION,TEST,export_csv,save_json
from study_lock import ROOT,verify_seal
from download import digest
from score import block_interval, direction

RESULT=ROOT/'experiments'
META={'variant','price','actual','changes','day','target_day','lower80','upper80'}


def read(h):
    meta=json.loads((RESULT/f'walk_{h}d.json').read_bytes())
    assert meta['dataset']==verify_seal()['design']['dataset']
    path=RESULT/f'walk_{h}d.parquet'
    assert digest(path.read_bytes())==meta['forecast_sha']
    return pq.ParquetFile(path),meta


def summarize(h,heldout=None):
    if heldout is None:
        file,meta=read(h)
        first,stop=VALIDATION,TEST
        ref=pq.ParquetFile(OUT/f'validation_{h}d.parquet')
    else:
        file,meta,first,stop=heldout
        ref=None
    names=[x for x in file.schema.names if x not in META]
    scores={k:[] for k in names}
    days=[]
    coverage=[]
    direction_count=np.zeros(len(names))
    hit_moves=np.zeros(len(names))
    pairs=moves=0
    for i in range(file.num_row_groups):
        table=file.read_row_group(i)
        origin=first+dt.timedelta(days=i)
        target=origin+dt.timedelta(days=h)
        assert target<stop and table['target_day'][0].as_py()==table['day'][0].as_py()+h
        if ref is not None:
            old=ref.read_row_group(i,columns=['variant_index','current_usd','actual_usd'])
            for a,b in [('variant','variant_index'),('price','current_usd'),('actual','actual_usd')]:
                np.testing.assert_array_equal(table[a].to_numpy(),old[b].to_numpy())
        valid=np.isfinite(table['actual'].to_numpy())
        def col(k):
            return table[k].to_numpy()[valid]
        current=col('price')
        future=col('actual')
        truth=np.log(future/current)
        n=len(truth)
        pairs+=n
        moving=truth!=0.
        moves+=moving.sum()
        row=dict(horizon=h,origin=str(origin),target=str(target),n=n)
        for j,name in enumerate(names):
            pred=col(name)
            est=current*np.exp(pred)
            if not np.isfinite(est).all():
                raise ValueError('Non-finite forecast '+name)
            residual=pred-truth
            usd=est-future
            hit=direction(pred)==direction(truth)
            direction_count[j]+=hit.sum()
            hit_moves[j]+=hit[moving].sum()
            mae=np.mean(abs(residual))
            scores[name].append([mae,np.mean(residual**2),np.mean(abs(usd)),np.mean(usd**2),
                                  np.mean(2*abs(usd)/(future+est))])
            row[name]=mae
        lo,hi=col('lower80'),col('upper80')
        assert np.all(lo<=col('RHM')) and np.all(col('RHM')<=hi)
        coverage.append([( (truth>=lo)&(truth<=hi) ).mean(),(hi-lo).mean(),
                         np.mean(current*(np.exp(hi)-np.exp(lo)))])
        days.append(row)
    assert pairs==meta['scored'] and file.num_row_groups==(stop-first).days-h
    original=json.loads((OUT/'metrics.json').read_bytes()) if ref is not None else []
    losses={name:np.array(values)[:,0] for name,values in scores.items()}
    out=[]
    for j,name in enumerate(names):
        mae,mse,dollar,usd2,smape=np.mean(scores[name],axis=0)
        item=dict(horizon=h,model=name,origins=len(days),scored=pairs,log_mae=mae,
                  skill=1-mae/losses['Persistence'].mean(),log_rmse=np.sqrt(mse),usd_mae=dollar,
                  usd_rmse=np.sqrt(usd2),smape=smape,direction=direction_count[j]/pairs,
                  direction_changes=hit_moves[j]/moves)
        for prior in original:
            if prior['horizon']==h and prior['model']==name:
                assert abs(mae-prior['log_mae'])<1e-11 and prior['pairs']==pairs
        out.append(item)
    cover,width,usd=np.mean(coverage,axis=0)
    print('Scored',h,pairs,'RHM',losses['RHM'].mean(),'persistence',losses['Persistence'].mean(),flush=True)
    return out,days,losses,dict(horizon=h,nominal=.8,coverage=cover,width_log=width,width_usd=usd)


def inference(losses):
    comparisons=[('RHM','RHM_no_graph'),('RHM','RHM_no_events'),('RHM','RHM_no_spread'),
                 ('RHM','RHM_price'),('RHM','Persistence'),('XGB','Persistence'),
                 ('XGB_graph','XGB'),('XGB_events','XGB'),('XGB_name','XGB_shuffled'),
                 ('XGB_full','XGB_direct_graph'),('LightGBM','Persistence'),('Ridge','Persistence')]
    rows=[]
    for a,b in comparisons:
        d=losses[a]-losses[b]
        lo,hi=block_interval(d,14)
        lo2,hi2=block_interval(d,28)
        # Exact conditional sign flips of non-overlapping block sums, including final short block.
        blocks=np.add.reduceat(d,np.arange(0,len(d),14))
        signs=2*((np.arange(2**len(blocks))[:,None]>>np.arange(len(blocks)))&1)-1
        p=float(np.mean(abs(signs@blocks)>=abs(blocks.sum())-1e-14))
        rows.append(dict(model=a,reference=b,delta=d.mean(),lower14=lo,upper14=hi,lower28=lo2,upper28=hi2,
                         wins=int((d<0).sum()),ties=int((d==0).sum()),p_block=p))
    peak=0
    for i,row in enumerate(sorted(rows,key=lambda r:r['p_block'])):
        peak=max(peak,min(1,row['p_block']*(len(rows)-i)))
        row['p_holm']=peak
    return rows


def compare():
    results,origins,cal=[],[],[]
    for h in HORIZONS:
        metrics,days,losses,coverage=summarize(h)
        results.extend(metrics)
        origins.extend(days)
        cal.append(coverage)
        if h==7:
            export_csv(RESULT/'paired_7d.csv',inference(losses))
    export_csv(RESULT/'validation.csv',results)
    export_csv(RESULT/'calibration.csv',cal)
    export_csv(RESULT/'daily.csv',origins)


if __name__=='__main__':
    compare()
