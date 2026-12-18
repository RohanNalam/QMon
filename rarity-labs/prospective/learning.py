"""Out-of-fold quantitative anchors and residual correction for the separate v2 study."""
import os
os.environ.setdefault('OMP_NUM_THREADS','2')
os.environ['OPENBLAS_NUM_THREADS']='1'
from .features import *
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from xgboost import XGBRegressor
from functools import lru_cache
from .core import utc
import pyarrow.parquet as pq
from verification.base import write,save,H

F=PRICE
FM=F+META
MIX=FM+REL+EVENT+SPREAD
NON_EVENT=[k for k in REL if k!='same_event']
FEATURES={'price':F,'metadata':FM,'price_event':F+EVENT,'price_graph':F+NON_EVENT,
          'full_direct':MIX,'v2':MIX,'no_graph':FM+EVENT,'no_event':FM+NON_EVENT,'no_spread':FM+REL+EVENT,
          'shuffled':FM+['shuffled'],'random':FM+['random_peer'],'placebo':FM+['placebo']}
RESIDUAL={'v2','no_graph','no_event','no_spread','shuffled','random','placebo'}
def indices(names):return [COLUMNS.index(k) for k in names]
def project(x,keys):return np.ascontiguousarray(x[:,indices(keys)])
def tree():
    return XGBRegressor(objective='reg:absoluteerror',n_estimators=36,max_depth=4,learning_rate=.08,
                         min_child_weight=80,tree_method='hist',max_bin=96,n_jobs=2,random_state=SEED,base_score=0.)
class Anchor:
    def __init__(self,x,y):
        self.idx=indices(['r1','r7','r30','market7','sigma30','changes30'])
        self.model=make_pipeline(StandardScaler(),Ridge(alpha=.02*len(y)))
        self.model.fit(np.array(x[:,self.idx],float),y)
        gap=x[:,COLUMNS.index('mean_gap')].astype(float)
        self.a=np.clip((gap@y)/max(1e-12,gap@gap),0.,1.)
    def __call__(self,x):
        stat=self.model.predict(np.array(x[:,self.idx],float))
        ou=self.a*x[:,COLUMNS.index('mean_gap')]
        return stat,ou,.5*stat+.5*ou
def sampling(p):
    rng=np.random.default_rng(20261217)
    ts=[];vs=[]
    for t in range(60,len(p)):
        ok=np.flatnonzero(np.isfinite(p[t-30:t+1]).all(0))
        v=rng.choice(ok,min(len(ok),120),replace=False)
        ts.extend([t]*len(v));vs.extend(v)
    return np.array(ts),np.array(vs)
def training(p,x,h,selection):
    t,v=selection
    ok=t+h<len(p);t=t[ok];v=v[ok]
    y=np.log(p[t+h,v]/p[t,v])
    ok=np.isfinite(y)
    t=t[ok];v=v[ok];y=y[ok];z=np.array(x[t,v])
    out=np.full(len(t),np.nan);cut=np.full(len(t),-1)
    for k in range(150,len(p),30):
        train=t+h<k
        valid=(t>=k)&(t<k+30)
        if valid.any() and train.sum()>2000:
            out[valid]=Anchor(z[train],y[train])(z[valid])[2]
            cut[valid]=np.max(t[train])+h
    assert np.all(cut[np.isfinite(out)]<t[np.isfinite(out)])
    return t,v,z,y,out,cut
def learn(sample,h,c,keys):
    t,v,x,y,out,cut=sample
    mask=(t+h<c)&np.isfinite(out)
    assert (cut[mask]<t[mask]).all() and max(t[mask])+h<c
    # All new learners share the residual sample. Original v1 is the saved external benchmark.
    z=x[mask];d=y[mask]
    a=Anchor(z,d)
    models={}
    for key in keys:
        target=d-out[mask] if key in RESIDUAL else d
        models[key]=tree().fit(project(z,FEATURES[key]),target)
    return a,models,int(mask.sum()),int(t[mask].max()+h)
def predict(fit,x,h):
    a,models,*_=fit
    stat,ou,q=a(x)
    preds={'statistical':stat,'OU_v2':ou,'quant':q,'recursive_OU':ou}
    for key,model in models.items():
        val=model.predict(project(x,FEATURES[key])).astype(float)
        preds[key]=val+q if key in RESIDUAL else val
    return preds
def scale(x,h):
    return np.clip(x[:,COLUMNS.index('ewma_sigma')]*np.sqrt(h),.01,.6)
def calibration(sample,h):
    t,_,x,y,_,_=sample
    fit=learn(sample,h,601,['v2'])
    allowed=(t>=601)&(t+h<693)
    q=predict(fit,x[allowed],h)['v2']
    e=(y[allowed]-q)/scale(x[allowed],h)
    return np.sort(e)
def propagation(sample,h,c):
    t,_,x,y,out,_=sample
    mask=(t+h<c)&np.isfinite(out)
    cols=['r1','r7','r30','mean_gap','market7']+REL[:7]+EVENT+SPREAD
    z=project(x[mask],cols).astype(float)
    a=make_pipeline(StandardScaler(),Ridge(alpha=len(z)*.02)).fit(z,(y-out)[mask])
    return dict(zip(cols,a[-1].coef_/a[0].scale_))
def moving_interval(diff):
    from verification.metrics import ci_matrix
    ci=ci_matrix(len(diff))@diff
    blocks=np.add.reduceat(diff,np.arange(0,len(diff),14))
    signs=2*((np.arange(2**len(blocks))[:,None]>>np.arange(len(blocks)))&1)-1
    pv=float(np.mean(abs(signs@blocks)>=abs(blocks.sum())-1e-14))
    return np.mean(diff),*np.percentile(ci,[2.5,97.5]),pv

def experiment():
    dev=development()
    p,dev_rarity=dev.prices,dev.rarity
    x=np.load(WORK/'features.npy',mmap_mode='r')
    select=sampling(p)
    score=[];folds=[];contrasts=[];cats=[];coefs=[]
    one_day={}
    for h in H:
        sample=training(p,x,h,select)
        np.savez_compressed(WORK/f'anchors_{h}.npz',t=sample[0],variant=sample[1],y=sample[3],oof=sample[4],last_target=sample[5])
        dist=calibration(sample,h)
        ref=pq.ParquetFile(f'data/research/experiments/walk_{h}d.parquet')
        daily=[];last_month=''
        for j in range(ref.num_row_groups):
            table=ref.read_row_group(j,columns=['variant','price','actual','day','target_day','Persistence','RHM','XGB','OU','Ridge'])
            t=693+j
            assert table['day'][0].as_py()==t and table['target_day'][0].as_py()==t+h<874
            month=str(dt.date(2024,2,8)+dt.timedelta(days=t))[:7]
            if last_month!=month:
                fit=learn(sample,h,t,list(FEATURES))
                if h==1:one_day[month]=fit[0].a
                folds.append(dict(month=month,h=h,n=fit[2],first_origin=t,last_label=fit[3]))
                coefs.append(dict(month=month,h=h,**propagation(sample,h,t)))
                print('Fitted',month,h,fit[2],flush=True)
                last_month=month
            allv=table['variant'].to_numpy()
            np.testing.assert_array_equal(allv,np.flatnonzero(np.isfinite(p[t-30:t+1]).all(0)))
            ok=np.isfinite(table['actual'].to_numpy())
            v=allv[ok]
            data=x[t,v]
            truth=np.log(p[t+h,v]/p[t,v])
            pred=predict(fit,data,h)
            pred['recursive_OU']=data[:,COLUMNS.index('mean_gap')]*(1-(1-one_day[month])**h)
            for name in ['Persistence','RHM','XGB','OU','Ridge']:
                pred[name]=table[name].to_numpy()[ok]
            lo,hi=np.quantile(dist,[.1,.9])
            width=scale(data,h)
            lower=pred['v2']+width*lo;upper=pred['v2']+width*hi
            residual=truth-pred['v2']
            facts=dict(h=h,t=t,n=len(v),coverage=np.mean((truth>=lower)&(truth<=upper)),
                      width=np.mean(p[t,v]*(np.exp(upper)-np.exp(lower))),mae=np.mean(p[t,v]*abs(np.exp(truth)-np.exp(pred['v2']))),
                      direction=np.mean(np.sign(truth)==np.sign(pred['v2'])),within5=np.mean(abs(np.expm1(-residual))<=.05+1e-12),
                      within10=np.mean(abs(np.expm1(-residual))<=.1+1e-12))
            for key,z in pred.items():facts[key]=np.mean(abs(z-truth))
            daily.append(facts)
            if h==7:
                event=(data[:,indices(EVENT[:2])].sum(1)>0)
                activity=data[:,COLUMNS.index('changes30')]
                for tag,mask in [('direct',event),('quiet',~event),('low_activity',activity<4),('high_activity',activity>=10),
                                   ('volatile',data[:,8]>.05),('under_5',p[t,v]<5),('over_25',p[t,v]>=25),
                                   ('young',data[:,COLUMNS.index('age')]<365),('promo',np.array([rr=='Promo' for rr in dev_rarity[v]]))]:
                    if mask.any():cats.append(dict(day=t,group=tag,n=mask.sum(),**{k:np.mean(abs(z[mask]-truth[mask])) for k,z in pred.items()}))
        write(WORK/f'daily_{h}.csv',daily)
        loss=lambda k: np.array([row[k] for row in daily])
        for key in pred:
            score.append(dict(h=h,model=key,cases=loss('n').sum(),origins=len(daily),log_mae=loss(key).mean(),
                         skill=1-loss(key).mean()/loss('Persistence').mean(),
                         **{k:loss(k).mean() if key=='v2' else '' for k in ['coverage','width','mae','direction','within5','within10']}))
        for key in ['RHM','XGB','Persistence','no_graph','no_event','no_spread','full_direct','quant','random','shuffled','placebo']:
            delta,l,u,pval=moving_interval(loss('v2')-loss(key))
            contrasts.append(dict(h=h,ref=key,delta=delta,lower=l,upper=u,p=pval))
        write(WORK/'summary.csv',score);write(WORK/'folds.csv',folds);write(WORK/'coefficients.csv',coefs)
        if cats:write(WORK/'segments.csv',cats)
    peak=0
    for i,r in enumerate(sorted(contrasts,key=lambda r:r['p'])):
        peak=max(peak,min(1.,r['p']*(len(contrasts)-i)));r['holm']=peak
    write(WORK/'contrasts.csv',contrasts)
    save(WORK/'completed.json',dict(utc=utc(),experimental=True,period='2026-01-01 to 2026-06-30',code=hashbytes(Path(__file__).read_bytes())))
if __name__=='__main__':
    experiment()
