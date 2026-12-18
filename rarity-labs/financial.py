"""Causal, calendar-day financial features on the isolated development panel."""
from pathlib import Path
import numpy as np
from study_lock import ROOT, development
from panel import export_csv, save_json
from download import utc,digest
from baselines import other_market

NAMES=['log_price','r1','r3','r7','r14','r30','r90','valid90','sigma30','sma7_gap','ema14_gap',
       'rsi14','drawdown30','age_unchanged','changes30','beta60','market7','market30','excess7',
       'last_jump','jump_rate','eligible']
FEATURES=ROOT/'financial.npy'


def exact_return(p, t, h):
    if t<h:
        return np.full(p.shape[1],np.nan)
    return np.log(p[t]/p[t-h])


def finance(panel, dest=None):
    p=panel.prices
    _,ids=np.unique(panel.product,return_inverse=True)
    n,m=p.shape
    shape=(n,m,len(NAMES))
    X=(np.lib.format.open_memmap(dest,mode='w+',shape=shape,dtype='f4')
       if dest else np.empty(shape,dtype='f4'))
    history=np.zeros((60,m))
    peer=np.zeros_like(history)
    ema=np.full(m,np.nan)
    age=np.zeros(m)
    equal=weighted=100.
    daily=[]
    for t,now in enumerate(p):
        good=np.isfinite(now)
        ret=exact_return(p,t,1)
        pairs=np.isfinite(ret)
        history[t%60]=ret
        peer[t%60]=other_market(ret,ids)
        if t and pairs.any():
            equal*=np.exp(ret[pairs].mean())
            weighted*=now[pairs].sum()/p[t-1,pairs].sum()
        daily.append(dict(day=panel.dates[t],available=int(good.sum()),pairs=int(pairs.sum()),
                          geometric=equal,price_weighted=weighted))
        ema=np.where(np.isfinite(ema),ema+(now-ema)*2/15,now)
        age=np.where(pairs & (ret==0),age+1,0)
        v=X[t]
        v.fill(0.)
        if t<30:
            continue
        idx=(t-np.arange(30))%60
        r=history[idx]
        benchmark=peer[idx]
        # Exactly 30 consecutive transitions required, matching the original benchmarks.
        eligible=np.isfinite(r).all(0)&np.isfinite(benchmark).all(0)
        r14=r[:14]
        gains=np.maximum(r14,0).sum(0)
        movement=abs(r14).sum(0)
        rsi=np.divide(gains,movement,out=np.full(m,.5),where=movement>0)
        valid=np.isfinite(history)&np.isfinite(peer)
        if t<60:
            valid[t+1:]=False
        count=valid.sum(0)
        xx=np.where(valid,peer,0.)
        xc=np.where(valid,xx-xx.sum(0)/np.maximum(1,count),0.)
        var=(xc*xc).sum(0)
        beta=np.divide((xc*np.where(valid,history,0.)).sum(0),var,out=np.zeros(m),where=var>1.e-20)
        r90=exact_return(p,t,90)
        m7=benchmark[:7].sum(0)
        sd=r.std(0)
        jump=np.abs(r)>np.maximum(3*sd,.08)
        data=[np.log(now),ret,exact_return(p,t,3),exact_return(p,t,7),exact_return(p,t,14),
              exact_return(p,t,30),r90,np.isfinite(r90),sd,np.log(p[t-6:t+1].mean(0)/now),
              np.log(ema/now),rsi,np.log(now/p[t-29:t+1].max(0)),age,(r!=0).sum(0),
              beta,m7,benchmark.sum(0),exact_return(p,t,7)-m7,jump[0],jump.mean(0),eligible]
        for j,col in enumerate(data):
            v[:,j]=np.where(np.isfinite(col),col,0.)
        v[~eligible,:]=0
    return X,daily


def build():
    p=development()
    tmp=FEATURES.with_suffix('.partial.npy')
    x,daily=finance(p,tmp)
    x.flush()
    del x
    tmp.replace(FEATURES)
    export_csv(ROOT/'market_indices.csv',daily)
    save_json(ROOT/'financial.json',dict(columns=NAMES,through=p.dates[-1],computed=utc(),
            code=digest(Path(__file__).read_bytes()),variant_definition='product ID and printing',
            weighting='paired positive consecutive quotes only, daily rebalanced; no missing price fill'))
    print('Index dates',len(daily),daily[-1],flush=True)


if __name__=='__main__':
    build()
