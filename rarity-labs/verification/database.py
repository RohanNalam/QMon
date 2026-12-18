"""Rebuild the eligible panel from raw SQLite rows, without using the existing panel loader."""
from .base import *
from contextlib import closing
import math

def audit():
    check()
    with closing(connect()) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA cache_size=-131072')
        db.execute('BEGIN')
        meta={(p,f):(d[:10],e) for p,f,d,e in db.execute('SELECT product_id,printing,release_date,eligible FROM card_variants JOIN cards USING(product_id) JOIN sets USING(group_id)')}
        assert {k for k,v in meta.items() if v[1]}==set(ids)
        days=list(db.execute('SELECT day,matched,unmatched FROM archives ORDER BY day'))
        assert [d for d,_,_ in days]==[date(t) for t in range(1043)]
        missed=dict(db.execute('SELECT day,count(*) FROM unmatched GROUP BY day'))
        prices=np.full((len(days),len(ids)),np.nan)
        seen=set()
        counts=dict(source=0,matched=0,unmatched=0,null=0,pre_release=0,screened=0,unchanged=0,pairs=0)
        previous={}
        byday=[]
        for t,(day,n,m) in enumerate(days):
            current={}
            x=0
            for pid,pr,p in db.execute("SELECT product_id,printing,market FROM prices WHERE day=? AND source='TCGCSV historical archive'",(day,)):
                x+=1
                key=pid,pr
                seen.add(key)
                release,ok=meta[key]
                if day<release:counts['pre_release']+=1
                if p is None:counts['null']+=1
                else:
                    assert math.isfinite(p) and p>0
                    current[key]=p
                    if key in previous:
                        counts['pairs']+=1
                        if previous[key]==p:counts['unchanged']+=1
                if ok and day>=release:
                    counts['screened']+=1
                    if p is not None:prices[t,ids[key]]=p
            previous=current
            assert x==n and m==missed.get(day,0)
            counts['matched']+=x
            counts['unmatched']+=m
            counts['source']+=x+m
            byday.append(dict(day=day,matched=x,unmatched=m,positive=int(np.isfinite(prices[t]).sum())))
            if t%150==0: print(day,counts,flush=True)
        counts.update(cards=len({key[0] for key in seen}),printings=len(seen),positive=int(np.isfinite(prices).sum()),
                      pilot=db.execute("SELECT count(*) FROM prices WHERE source='TCGCSV daily snapshot'").fetchone()[0])
        q=read('data/history.quality.json')
        for k,key in [('source','source_rows'),('matched','matched'),('cards','unique_cards'),('printings','unique_variants'),('screened','eligible_rows'),('null','null_market'),('unchanged','unchanged'),('pairs','adjacent_nonnull_pairs')]:
            assert counts[k]==q[key],(k,counts[k],q[key])
        train=prices[:693]
        active=np.isfinite(train).any(axis=0)
        counts['training']={'prices':int(np.isfinite(train).sum()),'products':len({v['product_id'] for v,a in zip(variants,active) if a}),'printings':int(active.sum()),'groups':len({v['group_id'] for v,a in zip(variants,active) if a}),'quantiles':np.nanpercentile(train,[10,50,90]).tolist()}
        for h in H:
            r=np.log(train[h:]/train[:-h]);counts['training'][str(h)]=dict(n=int(np.isfinite(r).sum()),flat=float((r==0).sum()/np.isfinite(r).sum()))
        np.save(O/'panel.npy',prices)
        write(O/'coverage.csv',byday)
        save(O/'database.json',counts)
        print(counts,flush=True)
if __name__=='__main__':audit()
