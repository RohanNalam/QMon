"""Retrospective catalog graph with an active universe recomputed every day."""
import datetime as dt
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import numpy as np
from panel import DB,export_csv,save_json
from study_lock import development,ROOT
from download import utc,digest
from financial import exact_return

EDGE=ROOT/'network.npy'
GRAPH=['set7','name7','name1','name_count']
EVENT=['notice','launch']
PROP=['spread1','spread2']
COLUMNS=GRAPH+EVENT+PROP+['permuted_name7']


def normalize(text):
    text=text.casefold().replace('’',"'").split(" - ")[0].split(' (')[0]
    text=re.sub(r"^.*?'s |^(?:mega |radiant |dark |light |m |shining |origin forme |teal mask |hearthflame mask |wellspring mask |cornerstone mask )","",text)
    return re.sub(r' (?:ex|gx|v|vmax|vstar|v-union|break|lv\.x|[xy] ex)$','',text).strip()


def identity(p):
    with closing(sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True)) as d:
        names={int(pid):normalize(d.execute('SELECT name FROM cards WHERE product_id=?',(int(pid),)).fetchone()[0])
               for pid in np.unique(p.product)}
    return np.array([names[k] for k in p.product])


def news(events,days,names,groups):
    """One calendar day lag. No headline arrives on its nominal publication day."""
    schedule=[]
    for e in events:
        pub=dt.date.fromisoformat(e['published'])
        launch=dt.date.fromisoformat(e['scheduled_release'])
        if launch<pub or not e['url'].startswith('https://press.pokemon.com/en/'):
            raise ValueError(e)
        mask=np.isin(names,[s.casefold() for s in e['entities']])
        if launch!=pub:
            schedule.append((pub,0,mask))
        schedule.append((launch,1,mask|(groups==e['group_id'])))
    for ds in days:
        d=dt.date.fromisoformat(ds)
        scores=np.zeros((2,len(groups)))
        for issued,kind,related in schedule:
            lag=(d-issued).days
            if 1<=lag<=28:
                scores[kind,related]+=2**(-(lag-1)/7)
        yield scores


def neighbors(group,product,values,active):
    """Row-normalized group average, excluding all alternate finishes of the same product."""
    valid=active&np.isfinite(values)
    def total(ids):
        n=np.bincount(ids[valid],minlength=ids.max()+1)
        s=np.bincount(ids[valid],weights=values[valid],minlength=len(n))
        return s[ids],n[ids]
    a,b=total(group)
    c,d=total(product)
    count=b-d
    return np.divide(a-c,count,out=np.zeros_like(a,dtype=float),where=count>0),count


def build_graph(p,names,events,dest=None):
    _,pid=np.unique(p.product,return_inverse=True)
    _,sid=np.unique(p.group,return_inverse=True)
    _,cid=np.unique(names,return_inverse=True)
    shape=(len(p.dates),len(pid),len(COLUMNS))
    result=(np.lib.format.open_memmap(dest,mode='w+',dtype='f4',shape=shape)
            if dest else np.zeros(shape,dtype='f4'))
    # Negative control: reassign active product names within current quote tiers and rarity.
    _,rar=np.unique(p.rarity,return_inverse=True)
    rng=np.random.default_rng(97421)
    rows=[]
    for t,(notice,launch) in enumerate(news(events,p.dates,names,p.group)):
        on=np.isfinite(p.prices[t])
        r7=exact_return(p.prices,t,7)
        r1=exact_return(p.prices,t,1)
        s,_=neighbors(sid,pid,r7,on)
        c,n=neighbors(cid,pid,r7,on)
        short,_=neighbors(cid,pid,r1,on)
        def step(x):
            return .5*(neighbors(sid,pid,x,on)[0]+neighbors(cid,pid,x,on)[0])
        direct=notice+launch
        first=step(direct)
        second=step(first)
        active,ix=np.unique(pid[on],return_index=True)
        rep=np.flatnonzero(on)[ix]
        bucket=rar[rep]*5+np.digitize(p.prices[t,rep],[1,5,25,100])
        a=np.argsort(bucket,kind='stable')
        b=np.lexsort((rng.random(len(active)),bucket))
        perm=np.zeros(pid.max()+1,dtype=int)
        perm[active[a]]=cid[rep[b]]
        shuffled,_=neighbors(perm[pid],pid,r7,on)
        result[t]=np.column_stack([s,c,short,np.log1p(n),notice,launch,first,second,shuffled])
        result[t,~on]=0
        rows.append(dict(day=p.dates[t],active=int(on.sum()),with_name_peer=int(((n>0)&on).sum()),
                         direct=int(((direct>0)&on).sum()),indirect_only=int(((direct==0)&(first>0)&on).sum())))
    return result,rows


if __name__=='__main__':
    p=development()
    labels=identity(p)
    events=json.loads(Path('events.json').read_bytes())
    temp=EDGE.with_suffix('.partial.npy')
    array,rows=build_graph(p,labels,events,temp)
    array.flush()
    del array
    temp.replace(EDGE)
    export_csv(ROOT/'network_daily.csv',rows)
    export_csv(ROOT/'nodes.csv', (dict(product_id=int(pid),printing=str(pr),group_id=int(group),name_key=str(key))
          for pid,pr,group,key in zip(p.product,p.printing,p.group,labels)))
    summary=dict(created=utc(),nodes=len(labels),groups=len(np.unique(p.group)),name_keys=len(np.unique(labels)),
                 notices=len(events),features=COLUMNS,through=p.dates[-1],events_sha256=digest(Path('events.json').read_bytes()))
    save_json(ROOT/'network.json',summary)
    print(summary,flush=True)
