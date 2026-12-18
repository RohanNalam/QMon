"""Causal v2 features. Development never opens a test prediction or test outcome."""
from .core import ROOT,put,hashbytes
from .publication import market,ordinal
import numpy as np
import csv,datetime as dt,json
from pathlib import Path
from types import SimpleNamespace
from scipy import sparse
from financial import NAMES,finance
from network import news
from study_lock import development

WORK=ROOT/'development'
SEED=178204
PRICE=NAMES[:-1]
META=['age','finish','rarity','set_size','range30','mean_gap','ewma_sigma','worst_drawdown','missing90','market_regime']
REL=['name','set','rarity_neighbors','vol_neighbors','corr','correlated_count','same_event','identity','artist','generation']
EVENT=['notice','release','delayed','market_event']
SPREAD=['via_name','via_set','via_rarity','via_corr','second_step','three_day_lag']
CONTROL=['shuffled','random_peer','placebo']
COLUMNS=PRICE+META+REL+EVENT+SPREAD+CONTROL
def read(name):return json.loads(Path(name).read_bytes())
def build_index(values):return np.unique(values,return_inverse=True)[1]
def groups_mean(keys,product,x,active):
    # Sparse membership reduction. Exclude all finishes with same product in the same relation.
    use=active & np.isfinite(x) & (keys>=0)
    if not use.any():return np.zeros(len(keys))
    group=np.maximum(0,keys)
    def calc(k):
        return (np.bincount(k[use],weights=x[use],minlength=k.max()+1)[k],
                np.bincount(k[use],minlength=k.max()+1)[k])
    num,den=calc(group)
    # product may cross volatility or event groups, so the product block may need a compound key
    if np.all(group[1:][product[1:]==product[:-1]]==group[:-1][product[1:]==product[:-1]]) and np.all(product[1:]>=product[:-1]):
        pid=product
    else:
        pid=build_index(group.astype('i8')*(product.max()+1)+product)
    sub,n=calc(pid)
    return np.divide(num-sub,den-n,out=np.zeros_like(num),where=(den>n)&(keys>=0))
def edges(p,t,labels,pid):
    # Sparse candidate matches from active peers only. All returns end at t-1.
    v=np.flatnonzero(np.isfinite(p[t-1]))
    rng=np.random.default_rng(SEED+t)
    links=[]
    for lab in labels:
        order=v[np.lexsort((rng.random(len(v)),lab[v]))]
        for shift in (1,2,-1):
            j=np.roll(order,shift)
            ok=(lab[order]==lab[j])&(pid[order]!=pid[j])
            links.append(np.array([order[ok],j[ok]]))
    i,j=np.unique(np.hstack(links),axis=1)
    w=p[max(0,t-181):t]
    r=np.log(w[1:]/w[:-1])
    r-=np.nanmean(r,axis=1,keepdims=True)
    scores=np.zeros(len(i))
    for start in range(0,len(i),5000):
        s=slice(start,start+5000)
        a,b=r[:,i[s]],r[:,j[s]]
        ok=np.isfinite(a)&np.isfinite(b)
        n=ok.sum(0)
        a=np.where(ok,a,0);b=np.where(ok,b,0)
        a-=np.where(ok,a.sum(0)/np.maximum(n,1),0)
        b-=np.where(ok,b.sum(0)/np.maximum(n,1),0)
        den=np.sqrt((a*a).sum(0)*(b*b).sum(0))
        scores[s]=np.where((n>=90)&(den>1e-14),(a*b).sum(0)/np.maximum(den,1e-14)*n/(n+60),0.)
    pos=scores>0
    w=sparse.csr_matrix((scores[pos],(i[pos],j[pos])),shape=(p.shape[1],)*2)
    return sparse.diags(1/np.maximum(w.sum(1).A1,1e-12))@w

def load_meta(count):
    with Path('data/final/variants.csv').open(encoding='utf8') as f:
        rows=list(csv.DictReader(f))[:count]
    def vals(k):return np.array([r[k] for r in rows])
    extra=Path('data/prospective/approved_entities.json')
    approved=read(extra) if extra.exists() else {}
    new=[]
    for key in ['species','artist','generation']:
        names=np.array([approved.get(r['product_id'],{}).get(key,'') for r in rows],str)
        new.append(np.where(names!='',build_index(names),-1))
    return rows,vals('name_key'),vals('group_id').astype(int),build_index(vals('product_id').astype(int)),build_index(vals('rarity')),build_index(vals('printing')),new

def build(p,financial,days,dest,live=False,notices=()):
    n,m=p.shape
    records,names,groups,pid,rar,pr,extra=load_meta(m)
    key=build_index(names)
    group=build_index(groups)
    release=np.load('output/verification/release.npy')[:m]
    register=read('events.json')
    if live:
        register+=read('events_final.json')
        for e in register:
            if e['expansion']=='Pitch Black':e['group_id']=24688
    output=np.lib.format.open_memmap(dest,mode='w+',dtype='f4',shape=((1 if live else n),m,len(COLUMNS)))
    decay=.5**(1/7)
    rng=np.random.default_rng(SEED)
    peak=np.zeros(m);worst=np.zeros(m);ew=np.zeros(m)
    lag=np.zeros((30,m));last=np.zeros(m)
    old=np.zeros(m);direct=np.zeros(m)
    graph=sparse.csr_matrix((m,m));membership=np.full(m,-1)
    count=np.zeros(m)
    for t,(notice,launch) in enumerate(news(register,days,names,groups)):
        if live and t==n-1:
            for matched,strength in notices:notice[matched]+=strength
        today=p[t]
        on=np.isfinite(today)
        peak=np.maximum(peak,np.where(on,today,0))
        worst=np.minimum(worst,np.where(on,np.log(np.where(on,today,1)/np.maximum(peak,.001)),0))
        if t:
            r=np.log(today/p[t-1])
            ew=np.where(np.isfinite(r),.94*ew+.06*r*r,0.)
        direct=notice+launch
        active_event=(direct>0)&on
        membership=np.where(active_event,t,membership)
        prev=last.copy()
        last=last*decay+direct
        delayed=lag[(t-3)%30].copy()
        placebo=lag[t%30].copy()
        lag[t%30]=direct
        if t<60 or (live and t!=n-1):continue
        if t%30==0 or live:
            graph=edges(p,t,[key,group,rar],pid)
            count=graph.getnnz(axis=1)
        history=p[t-29:t+1]
        # Compute only from observed dates. Eligibility still requires 31 consecutive prices.
        logs=np.log(np.where(np.isfinite(history),history,1))
        ret=np.log(p[t-1]/p[t-8])
        valid=np.isfinite(p[t-1])
        def peer(k,x):return groups_mean(k,pid,x,valid)
        def corr(x):
            ok=valid&np.isfinite(x)
            return (graph@np.where(ok,x,0))/np.maximum(graph@ok.astype(float),1e-10)
        vol=np.digitize(financial[t-1,:,8],[.005,.015,.05,.15])
        tier=np.digitize(np.nan_to_num(p[t-1]),[1,5,25,100])
        bands=rar*5+tier
        shuffle=np.full(m,-1)
        idx=np.flatnonzero(valid)
        a=idx[np.argsort(bands[idx],kind='stable')]
        b=idx[np.lexsort((rng.random(len(idx)),bands[idx]))]
        shuffle[a]=key[b]
        # Cross-finish contamination is blocked by compound group/product subtraction.
        rand=ret.copy()
        rand[:]=np.nan
        alt=rng.permutation(idx)
        rand[idx]=np.where(pid[idx]!=pid[alt],ret[alt],np.nan)
        first=[peer(k,prev) for k in [key,group,rar]]+[corr(prev)]
        two=peer(group,first[0])*.5+peer(key,first[1])*.5
        local=[np.maximum(t-release,0),pr,rar,np.bincount(group[valid],minlength=group.max()+1)[group],
               logs.max(0)-logs.min(0),logs.mean(0)-logs[-1],np.sqrt(ew),worst,
               (~np.isfinite(p[max(0,t-89):t+1])).sum(0),np.sign(financial[t,:,17])*np.digitize(abs(financial[t,:,17]),[.01,.05])]
        rel=[peer(key,ret),peer(group,ret),peer(rar,ret),peer(vol,ret),corr(ret),count,
             peer(np.where(membership>=t-28,membership,-1),ret),*[peer(e,ret) for e in extra]]
        event=[notice,launch,delayed,np.full(m,float(direct[on].mean()) if on.any() else 0)]
        spread=[*first,two,peer(key,delayed)]
        data=np.column_stack([financial[t,:,:-1],*local,*rel,*event,*spread,peer(shuffle,ret),rand,placebo])
        output[-1 if live else t]=np.nan_to_num(data,nan=0.,posinf=0.,neginf=0.)
        if t%120==0:print('Features',days[t],graph.nnz,flush=True)
    output.flush()
    return output

def prepare():
    WORK.mkdir(exist_ok=True,parents=True)
    x=development()
    f=np.load('data/research/financial.npy',mmap_mode='r')
    assert len(f)==len(x.prices)==874
    tmp=WORK/'features.partial.npy'
    build(x.prices,f,x.dates,tmp)
    tmp.replace(WORK/'features.npy')
    print('development features through',x.dates[-1],flush=True)
if __name__=='__main__':prepare()
