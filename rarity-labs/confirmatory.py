"""One locked retrospective evaluation. Resume interrupted work without reselecting models."""
from run_research import sample_days, Fit, matrix, combine, MIX, scale, train_mask
from check_design import refits
from network import identity, build_graph
from financial import finance
from study_lock import development, ROOT, verify_seal
from compare import RESULT, inference, summarize
from economics import run_economics, SCENARIOS
from panel import DB, HORIZONS, TEST, END, Panel, export_csv, save_json
from download import digest, utc
import datetime as dt
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

FINAL=Path('data/final')
LOCK=Path('confirmatory.lock.json')
CODE=['study.lock.json','events.json','events_final.json','financial.py','network.py','check_design.py',
      'research_models.py','run_research.py','confirmatory.py','compare.py','economics.py',
      'score.py','study_lock.py','panel.py','baselines.py','cohort.json']
CUTOFF=END+dt.timedelta(days=1)


def frozen_plan():
    verify_seal()
    validation={}
    for h in HORIZONS:
        meta=json.loads((RESULT/f'walk_{h}d.json').read_bytes())
        for source,sha in meta['code'].items():
            if digest(Path(source).read_bytes())!=sha:
                raise ValueError('Training code changed '+source)
        validation[str(h)]=dict(weights=[meta['weights'][k] for k in MIX],radius=meta['radius'],
                                training_version=meta['versions'],forecast_sha=meta['forecast_sha'])
    return dict(code={k:digest(Path(k).read_bytes()) for k in CODE},parameters=validation,
        validation_scores=digest((RESULT/'validation.csv').read_bytes()),simulation=SCENARIOS,
        start=str(TEST),end=str(END),experiment='A, retrospective, no prospective sentiment',
        comparison='RHM minus RHM_no_graph, date-weighted absolute log error at 7 days',
        inference='Paired 14-day moving block bootstrap; 28-day sensitivity; 12 Holm-adjusted sign tests',
        refitting='Daily features, monthly fixed-rule expanding fit on matured labels only. No test tuning.',
        release='Open aggregate scores only after all horizons finish.')


def freeze():
    plan=frozen_plan()
    if not LOCK.exists():
        with LOCK.open('x',encoding='utf8') as f:
            json.dump(dict(locked_utc=utc(),plan=plan),f,indent=2)
    check_plan()


def check_plan():
    saved=json.loads(LOCK.read_bytes())
    if saved['plan']!=json.loads(json.dumps(frozen_plan())):
        raise RuntimeError('Frozen protocol differs')
    return saved['plan']


def full_panel():
    dev=development()
    dates=dev.dates+[str(TEST+dt.timedelta(days=i)) for i in range((CUTOFF-TEST).days)]
    with closing(sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True)) as db:
        meta=list(zip(dev.product,dev.printing,dev.rarity,dev.group))
        original={(int(p),str(f)) for p,f,_,_ in meta}
        for rec in db.execute("""SELECT product_id,printing,rarity,group_id FROM card_variants JOIN cards
                           USING(product_id) WHERE eligible=1 ORDER BY product_id,printing"""):
            if rec[:2] not in original:
                meta.append(rec)
        ids={(int(p),str(f)):i for i,(p,f,_,_) in enumerate(meta)}
        days={day:t for t,day in enumerate(dates)}
        p=np.full((len(dates),len(meta)),np.nan)
        q=np.zeros_like(p,dtype=bool)
        n,m=dev.prices.shape
        p[:n,:m],q[:n,:m]=dev.prices,dev.quotes
        for day,pid,pr,price in db.execute('SELECT day,product_id,printing,market FROM study_prices WHERE day>=?',(str(TEST),)):
            i,j=days[day],ids[pid,pr]
            if q[i,j]:
                raise ValueError('Duplicate study price')
            q[i,j]=True
            if price and price>0:
                p[i,j]=price
        if q.sum()!=json.loads(DB.with_suffix('.audit.json').read_bytes())['study_rows']:
            raise ValueError('Cohort count mismatch')
    return Panel(dates,*map(np.asarray,zip(*meta)),p,q)


def arrays(p):
    events=json.loads(Path('events.json').read_bytes())+json.loads(Path('events_final.json').read_bytes())
    for e in events:
        if e['expansion']=='Pitch Black':
            e['group_id']=24688
    x,daily=finance(p,FINAL/'financial.npy')
    export_csv(FINAL/'market_indices.csv',daily)
    labels=identity(p)
    g,rows=build_graph(p,labels,events,FINAL/'network.npy')
    export_csv(FINAL/'network_daily.csv',rows)
    for new,fn in [(x,'financial.npy'),(g,'network.npy')]:
        prior=np.load(ROOT/fn,mmap_mode='r')
        for t in range(len(prior)):
            np.testing.assert_allclose(new[t,:prior.shape[1]],prior[t],atol=1e-6,rtol=1e-5)
        new.flush()
    export_csv(FINAL/'variants.csv',(dict(variant=i,product_id=pid,printing=pr,rarity=rar,group_id=grp,name_key=key)
              for i,(pid,pr,rar,grp,key) in enumerate(zip(p.product,p.printing,p.rarity,p.group,labels))))
    return x,g


def evaluate_horizon(p,x,g,sample,h,params):
    # Test labels are read for scheduled monthly refits only if already observed.
    t,j,all_features=sample
    w=np.array(params['weights'])
    radius=params['radius']
    start_index=p.dates.index(str(TEST))
    window=SimpleNamespace(split=start_index,dates=p.dates)
    tmp=FINAL/f'test_{h}d.partial'
    dst=tmp.with_suffix('.parquet')
    writer=None
    folds=[]
    scored=0
    try:
        for start,end in refits(window,h):
            allowed=train_mask(t,h,start)
            tr,ids=t[allowed],j[allowed]
            assert (tr+h).max()<start
            response=np.log(p.prices[tr+h,ids]/p.prices[tr,ids])
            valid=np.isfinite(response)
            model=Fit(all_features[allowed][valid],response[valid],h)
            folds.append(dict(start=p.dates[start],end=p.dates[end-1],training_rows=int(valid.sum()),
                            train_through=p.dates[tr[valid].max()+h],last_target=p.dates[end-1+h]))
            print(utc(),h,p.dates[start],'frozen monthly rule',flush=True)
            for lo in range(start,end,8):
                batch=[]
                for i in range(lo,min(end,lo+8)):
                    keys=np.flatnonzero(x[i,:,-1])
                    independent=np.flatnonzero(np.isfinite(p.prices[i-30:i+1]).all(0))
                    np.testing.assert_array_equal(keys,independent)
                    batch.append((i,keys,matrix(p.prices,x,g,i,keys)))
                z=np.vstack([b[2] for b in batch])
                preds=combine(model.predict(z),w)
                width=radius*scale(z,h)
                pos=0
                for i,keys,_ in batch:
                    s=slice(pos,pos+len(keys))
                    pos+=len(keys)
                    current=p.prices[i,keys]
                    future=p.prices[i+h,keys]
                    vals=dict(variant=keys.astype('i4'),price=current,actual=pa.array(future,mask=~np.isfinite(future)),
                              changes=x[i,keys,14].astype('i1'))
                    vals.update({k:v[s] for k,v in preds.items()})
                    vals.update(lower80=preds['RHM'][s]-width[s],upper80=preds['RHM'][s]+width[s],
                                day=np.full(len(keys),i,dtype='i2'),target_day=np.full(len(keys),i+h,dtype='i2'))
                    table=pa.table(vals)
                    if writer is None:
                        writer=pq.ParquetWriter(tmp,table.schema,compression='zstd',compression_level=2)
                    writer.write_table(table)
                    scored+=int(np.isfinite(future).sum())
    finally:
        if writer is not None:
            writer.close()
    tmp.replace(dst)
    # Forecast beyond the archive with the last scheduled fit; these estimates are not evaluated.
    i=len(p.dates)-1
    k=np.flatnonzero(x[i,:,-1])
    z=matrix(p.prices,x,g,i,k)
    generated=utc()
    pred=combine(model.predict(z),w)
    half=radius*scale(z,h)
    latest=pa.table(dict(variant=k,price=p.prices[i,k],**pred,
                         lower80=pred['RHM']-half,upper80=pred['RHM']+half))
    pq.write_table(latest,FINAL/f'latest_{h}d.parquet',compression='zstd')
    save_json(FINAL/f'test_{h}d.json',dict(scored=scored,folds=folds,sha256=digest(dst.read_bytes()),
       lock=digest(LOCK.read_bytes()),latest_forecast_generated=generated,as_of=str(END),
       target=str(END+dt.timedelta(days=h))))


def execute():
    plan=check_plan()
    FINAL.mkdir(exist_ok=True)
    if (FINAL/'completed.json').exists():
        raise RuntimeError('Final evaluation already released. Do not reuse this test period.')
    print(utc(),'Reading locked panel',flush=True)
    p=full_panel()
    x,g=arrays(p)
    sample=sample_days(p,x,g)
    for h in HORIZONS:
        if not (FINAL/f'test_{h}d.json').exists():
            evaluate_horizon(p,x,g,sample,h,plan['parameters'][str(h)])
    check_plan()
    results,origins,cal=[],[],[]
    for h in HORIZONS:
        meta=json.loads((FINAL/f'test_{h}d.json').read_bytes())
        path=FINAL/f'test_{h}d.parquet'
        if meta['lock']!=digest(LOCK.read_bytes()) or digest(path.read_bytes())!=meta['sha256']:
            raise ValueError('Changed forecast')
        file=pq.ParquetFile(path)
        metrics,days,losses,coverage=summarize(h,(file,meta,TEST,CUTOFF))
        results.extend(metrics)
        origins.extend(days)
        cal.append(coverage)
        if h==7:
            export_csv(FINAL/'paired_7d.csv',inference(losses))
            run_economics(p,file,FINAL)
    export_csv(FINAL/'results.csv',results)
    export_csv(FINAL/'calibration.csv',cal)
    export_csv(FINAL/'daily.csv',origins)
    save_json(FINAL/'completed.json',dict(released=utc(),lock=digest(LOCK.read_bytes()),
                    scores=digest((FINAL/'results.csv').read_bytes()),reusable=False))
    print(utc(),'Locked evaluation complete')


if __name__=='__main__':
    import sys,msvcrt
    with (ROOT/'evaluator.lock').open('a+b') as mutex:
        msvcrt.locking(mutex.fileno(),msvcrt.LK_NBLCK,1)
        if sys.argv[1:]==['freeze']:
            freeze()
        elif sys.argv[1:]==['evaluate']:
            execute()
        else:
            raise SystemExit('Specify freeze or evaluate')
