"""Independently count and score archived predictions, never fit a predictor."""
from .base import *
from contextlib import closing
from scipy import sparse
import pyarrow as pa
import itertools
import time

def ci_matrix(n,block=14,seed=7142026):
    rng=np.random.default_rng(seed)
    start=rng.integers(n-block+1,size=(5000,(n+block-1)//block))
    idx=(start[:,:,None]+np.arange(block)).reshape(len(start),-1)[:,:n]
    count=np.zeros((len(start),n))
    np.add.at(count,(np.arange(len(start))[:,None],idx),1/n)
    return count

def inference(a,b,groups):
    diff=a-b
    n=len(diff)
    delta=float(np.mean(diff))
    sums=np.add.reduceat(diff,np.arange(0,n,14))
    signs=np.array(list(itertools.product((-1,1),repeat=len(sums))))
    pv=np.mean(np.abs(signs@sums)>=abs(diff.sum())-1e-14)
    lim=np.concatenate([np.quantile(g@diff,[.025,.975]) for g in groups])
    return [delta,*lim,pv,int((diff<0).sum()),int((diff==0).sum())]

def paired(folder,loss,names):
    checks=[]
    paired=rows(folder/'paired_7d.csv')
    groups=[ci_matrix(len(loss),k) for k in (14,28)]
    for rec in paired:
        got=inference(loss[:,names.index(rec['model'])],loss[:,names.index(rec['reference'])],groups)
        ref=[float(rec[x]) for x in ['delta','lower14','upper14','lower28','upper28','p_block','wins','ties']]
        np.testing.assert_allclose(got,ref,atol=2e-12)
        checks.append(got[5])
    order=np.argsort(checks)
    holm=np.minimum(1,np.maximum.accumulate(np.array(checks)[order]*np.arange(len(checks),0,-1)))
    np.testing.assert_allclose(holm,[float(paired[i]['p_holm']) for i in order])
    return paired

def split_groups(vid,price,day,age,vol,changes,rarity,events):
    bins={'rarity':rarity[vid], 'price':np.digitize(price,[1,5,25,100]),
          'age':np.digitize(day-age[vid],[365,1095,3650]),
          'activity':np.digitize(changes,[1,4,10]), 'volatility':np.digitize(vol,[.01,.05]),
          'events':events.astype(int)}
    r=[]; offset=0
    for key,vals in bins.items():
        r.append(vals+offset)
        offset+=len(LABELS[key])
    mat=sparse.csr_matrix((np.ones(len(vid)*len(r)),(np.concatenate(r),np.tile(np.arange(len(vid)),len(r)))),shape=(offset,len(vid)))
    return mat

def check_samples(p):
    rng=np.random.default_rng(20261217)
    chosen=[]
    streak=np.zeros(p.shape[1],int)
    eligible=np.zeros_like(p,bool)
    for t,price in enumerate(p):
        streak=np.where(np.isfinite(price),streak+1,0)
        eligible[t]=streak>=31
        if t>=60:
            idx=np.flatnonzero(eligible[t])
            j=rng.choice(idx,min(120,len(idx)),replace=False)
            chosen.extend((t,i) for i in j)
    day,vid=np.array(chosen).T
    recs=[]
    for h in H:
        ok=day+h<len(p)
        t=day[ok];v=vid[ok]
        t=t[np.isfinite(p[t+h,v])]
        for directory,file in [(V,'walk'),(A,'test')]:
            meta=read(directory/f'{file}_{h}d.json')
            for fold in meta['folds']:
                when=fold.get('start',fold.get('forecast_from'))
                limit=(dt.date.fromisoformat(when)-dt.date(2024,2,8)).days
                used=t[t+h<limit]
                assert fold['training_rows']==len(used)
                assert date(used.max()+h)==fold.get('train_through',fold.get('last_training_target'))
                recs.append(dict(h=h,fit=when,last_label=date(used.max()+h),cases=len(used)))
            if directory==V:
                cut=lambda d:(dt.date.fromisoformat(d)-dt.date(2024,2,8)).days
                for key,s,e in [('tune_n','2025-06-01','2025-10-01'),('calibration_n','2025-10-01','2026-01-01')]:
                    assert np.sum((t>=cut(s))&(t+h<cut(e)))==meta[key]
    write(O/'fits.csv',recs)
    return eligible

def score(folder,h,p,eligible,age,rarity,fin,graph):
    test=folder==A
    split='test' if test else 'validation'
    path=folder/(('test' if test else 'walk')+f'_{h}d.parquet')
    meta=read(path.with_suffix('.json'))
    assert sha(path)==meta['sha256' if test else 'forecast_sha']
    scored=[r for r in rows(folder/('results.csv' if test else 'validation.csv')) if int(r['horizon'])==h]
    names=[r['model'] for r in scored]
    assert names[0]=='Persistence' and len(names)==26
    m=len(names)
    head=['log_mae','log_mse','usd_mae','usd_mse','smape','mape','within5','within10','direction']
    a=pq.ParquetFile(path)
    start=874 if test else 693
    assert a.num_row_groups==(169 if test else 181)-h
    nb=sum(map(len,LABELS.values()))
    grouped=np.zeros((nb,m,len(head)))
    gn=np.zeros(nb); gc=np.zeros((nb,3))
    per=np.zeros((p.shape[1],m,5))
    counts=np.zeros(p.shape[1],int)
    daily=[];freq=[];covers=[];dd=[];moves=0;correct=np.zeros(m)
    for i in range(a.num_row_groups):
        tab=a.read_row_group(i)
        t=i+start
        def col(k):return tab[k].to_numpy()
        assert np.all(col('day')==t) and np.all(col('target_day')==t+h)
        v=col('variant')
        np.testing.assert_array_equal(v,np.flatnonzero(eligible[t]))
        np.testing.assert_array_equal(col('price'),p[t,v])
        np.testing.assert_array_equal(col('actual'),p[t+h,v])
        good=np.isfinite(col('actual'))
        v=v[good]
        q=p[t,v]; y=p[t+h,v]
        truth=np.log(y/q)
        pred=np.stack([col(k)[good] for k in names],axis=1)
        assert np.isfinite(pred).all()
        price=np.exp(pred)*q[:,None]
        err=abs(pred-truth[:,None])
        usd=abs(price-y[:,None])
        ratio=usd/y[:,None]
        sign=lambda z: np.where(np.abs(z)<=1.e-12,0,np.sign(z))
        hit=sign(pred)==sign(truth[:,None])
        moving=truth!=0
        moves+=int(moving.sum()); correct+=hit[moving].sum(0)
        # Inclusive tolerance in USD, with a small guard for binary representation at exact boundaries.
        metrics=[err,err*err,usd,usd*usd,2*usd/(price+y[:,None]),ratio,ratio<=.05+1e-12,ratio<=.10+1e-12,hit]
        daily.append(np.stack([x.mean(0) for x in metrics],axis=1));freq.append(len(v))
        lo,hi=col('lower80')[good],col('upper80')[good]
        bh=np.column_stack([(lo<=truth)&(truth<=hi),hi-lo,q*(np.exp(hi)-np.exp(lo))])
        covers.append(bh.mean(0))
        counts[v]+=1
        per[v]+=np.stack([metrics[j] for j in [6,7,8,0,2]],axis=2)
        mat=split_groups(v,q,t,age,fin[t,v,8],col('changes')[good],rarity,graph[t,v,4:6].sum(1)>0)
        gn+=mat@np.ones(len(v));gc+=mat@bh
        for j,x in enumerate(metrics):grouped[:,:,j]+=mat@x
        k=names.index('RHM')
        z=pred[:,k]
        dd.append([len(v),z.sum(),z@z,truth.sum(),truth@truth,(abs(z)<1e-12).sum(),(truth==0).sum()])
    daily=np.asarray(daily); freq=np.array(freq)
    assert freq.sum()==meta['scored']
    mu=daily.mean(0)
    loss=daily[:,:,0]
    boots=ci_matrix(len(daily))@loss
    low,high=np.percentile(boots,[2.5,97.5],axis=0)
    out=[]
    for i,r in enumerate(scored):
        d=dict(zip(head,mu[i]))
        d.update(usd_rmse=np.sqrt(d.pop('usd_mse')),log_rmse=np.sqrt(d.pop('log_mse')),
                 skill=1-d['log_mae']/mu[0,0],direction=np.average(daily[:,i,8],weights=freq),
                 direction_changes=correct[i]/moves)
        for k,value in d.items():
            if k in r:np.testing.assert_allclose(float(r[k]),value,rtol=1.e-9,atol=1.e-11,err_msg=k+names[i])
        out.append(dict(period=split,h=h,model=names[i],origins=len(freq),cases=freq.sum(),missing=a.metadata.num_rows-freq.sum(),**d,
                        lower14=low[i],upper14=high[i]))
    if h==7:paired(folder,loss,names)
    calibration=next(r for r in rows(folder/'calibration.csv') if int(r['horizon'])==h)
    np.testing.assert_allclose(np.mean(covers,axis=0),[float(calibration[k]) for k in ('coverage','width_log','width_usd')])
    category=[]
    for j,(factor,group) in enumerate((f,g) for f,tags in LABELS.items() for g in tags):
        if not gn[j]:continue
        for k,name in enumerate(names):
            item=dict(zip(head,grouped[j,k]/gn[j]))
            item.update(log_rmse=np.sqrt(item.pop('log_mse')),usd_rmse=np.sqrt(item.pop('usd_mse')),
                        skill=1-grouped[j,k,0]/grouped[j,0,0] if grouped[j,0,0] else None)
            category.append(dict(period=split,h=h,factor=factor,group=group,model=name,cases=int(gn[j]),**item,
                                 coverage=gc[j,0]/gn[j] if name=='RHM' else None,width_usd=gc[j,2]/gn[j] if name=='RHM' else None))
    np.savez_compressed(O/f'by_card_{split}_{h}.npz',totals=per,counts=counts,names=names)
    n,s,sq,u,uu,zero,flat=np.sum(dd,0)
    dispersion=dict(period=split,h=h,n=int(n),pred_sd=np.sqrt(sq/n-(s/n)**2),observed_sd=np.sqrt(uu/n-(u/n)**2),
                    zero=zero/n,observed_flat=flat/n)
    print(split,h,dispersion,flush=True)
    return out,category,dispersion

def main():
    global LABELS
    check()
    while not (O/'database.json').exists():
        if Path('sql_recheck.err').exists() and Path('sql_recheck.err').stat().st_size:raise RuntimeError('Check SQL audit')
        time.sleep(5)
    p=np.load(O/'panel.npy',mmap_mode='r')
    eligible=check_samples(p)
    with closing(connect()) as db:
        rel=dict(db.execute('SELECT group_id,substr(release_date,1,10) FROM sets'))
    age=np.array([(dt.date.fromisoformat(rel[int(v['group_id'])])-dt.date(2024,2,8)).days for v in variants])
    np.save(O/'release.npy',age)
    rarity,code=np.unique([r['rarity'] for r in variants],return_inverse=True)
    LABELS={'rarity':rarity,'price':['under 1','1–5','5–25','25–100','100+'],'age':['under 1y','1–3y','3–10y','10y+'],
            'activity':['0','1–3','4–9','10+'],'volatility':['under 1%','1–5%','5%+'],'events':['no direct pulse','direct pulse']}
    fin=np.load(A/'financial.npy',mmap_mode='r')
    graph=np.load(A/'network.npy',mmap_mode='r')
    out=[];cats=[];disp=[]
    for folder in [A,V]:
        for h in [7,1,3,14,30]:
            a,c,d=score(folder,h,p,eligible,age,code,fin,graph)
            out+=a;cats+=c;disp.append(d)
            write(O/'scores.csv',out); write(O/'subgroups.csv',cats);write(O/'historical-dispersion.csv',disp)
    save(O/'verified.json',dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(),lock=sha('confirmatory.lock.json'),
                                model_horizons=len(out),prediction_pairs=sum(r['cases'] for r in out if r['model']=='RHM'),
                                checked_all_keys=True,paired_tests=24,independent_retraining=False))
if __name__=='__main__':main()
