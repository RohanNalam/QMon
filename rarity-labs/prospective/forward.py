"""Portable v2 fits and time-stamped, genuinely future direct-horizon estimates."""
from .learning import *
from .publication import market,publish,latest,encode,add
from .core import connect,job,write_once,now
from contextlib import closing
import pyarrow as pa
import hashlib,io
import xgboost as xgb
import tempfile
from network import normalize

def signature():
    return hashbytes(b''.join(Path('prospective/'+name+'.py').read_bytes()
                              for name in ('features','learning','forward','publication')))
def train(db):
    with job(db,'retrain') as log:
        latest_build=latest(db)
        code=signature()
        version='RHM-v2_'+now().strftime('%Y%m')+'_'+code[:12]
        dest=ROOT/'models'/version
        if (dest/'manifest.json').exists():
            log.append('Current '+version)
            return version
        dest.mkdir(parents=True,exist_ok=True)
        dev=development()
        p=dev.prices
        x=np.load(WORK/'features.npy',mmap_mode='r')
        selection=sampling(p)
        checks=[]
        for h in range(1,31):
            checkpoint=dest/f'{h}.json'
            if checkpoint.exists():
                checks.append(read(checkpoint))
                continue
            sample=training(p,x,h,selection)
            dist=calibration(sample,h)
            a,models,n,final=learn(sample,h,len(p),['v2'])
            z,linear=a.model.steps[0][1],a.model.steps[1][1]
            coef=linear.coef_/z.scale_
            intercept=linear.intercept_-z.mean_@coef
            model=models['v2'].get_booster()
            blob=bytes(model.save_raw(raw_format='ubj'))
            write_once(dest/f'{h}.ubj',blob)
            record=dict(h=h,coefficients=coef.tolist(),intercept=float(intercept),ou=float(a.a),indices=a.idx,
                       calibration=dist.tolist(),n=n,last_target=final,booster=hashbytes(blob),features=MIX)
            put(checkpoint,record)
            checks.append(record)
            print('Daily model',h,n,flush=True)
        manifest=dict(version=version,code=code,trained=utc(),last_training_date=dev.dates[-1],
                      development=Path('data/research/development.sha256').read_text().strip(),
                      models=[hashbytes((dest/f'{h}.json').read_bytes()) for h in range(1,31)],
                      graph=hashbytes(Path('prospective/features.py').read_bytes()),xgboost=xgb.__version__,
                      locked_test_used_for_fitting=False)
        put(dest/'manifest.json',manifest)
        log.append(version)
        return version
def conditions(db,build,asof,m):
    rows=list(db.execute("SELECT key,record FROM signals WHERE available<=? AND available>=? ORDER BY key",
                         (asof,add(build['day'],-28))))
    exposed=[]; keys=[]
    meta=load_meta(m)
    for row in rows:
        signal=json.loads(row['record'])
        if signal.get('verified') is not True or signal.get('event_type') not in ('announcement','release','reprint'):continue
        if not signal.get('published') or signal['published']>asof:continue
        mask=np.array([int(v['product_id']) in signal['product_ids'] or int(v['group_id']) in signal['group_ids']
                       or v['name_key'] in signal['characters'] for v in meta[0]])
        if mask.any():
            lag=ordinal(asof[:10])-ordinal(signal['published'][:10])
            if 0<=lag<=28:
                exposed.append((mask,2**(-lag/7)));keys.append(row['key'])
    return exposed,keys

def uncertainty(z,sd,errors,base):
    # Forecast distribution from out-of-time standardized calibration residuals.
    # Returns three conditional quantiles and transparent tail/mean proxies.
    q10,med,q90=np.quantile(errors,[.1,.5,.9])
    levels=np.quantile(errors,(np.arange(128)+.5)/128)
    samples=z[:,None]+sd[:,None]*levels
    threshold=-z/sd
    below=np.searchsorted(errors,threshold,side='left')/len(errors)
    above=1-np.searchsorted(errors,threshold,side='right')/len(errors)
    return dict(q10=base*np.exp(z+sd*q10),q50=base*np.exp(z+sd*med),q90=base*np.exp(z+sd*q90),
                mean=base*np.exp(samples).mean(1),prob_up=above,prob_down=below,
                log_sigma=samples.std(1),downside=np.expm1(z+sd*q10))
def frames(dest,x,v,price,manifest):
    for h in range(1,31):
        meta=(dest/f'{h}.json').read_bytes()
        assert hashbytes(meta)==manifest['models'][h-1]
        r=json.loads(meta)
        file=dest/f'{h}.ubj'
        assert hashbytes(file.read_bytes())==r['booster']
        model=xgb.Booster(params={'nthread':2})
        model.load_model(file)
        stat=x[:,r['indices']].astype('f8')@np.array(r['coefficients'])+r['intercept']
        ou=x[:,COLUMNS.index('mean_gap')]*r['ou']
        q=(stat+ou)/2
        z=q+model.inplace_predict(project(x,r['features']))
        result=dict(variant=v,price=price,point=price*np.exp(z),log_return=z,anchor_log=q,correction_log=z-q,
                    **uncertainty(z,scale(x,h),np.asarray(r['calibration']),price))
        if h in [1,3,7,14,30]:
            # Tree SHAP for the correction component only. Select the largest absolute contribution.
            sv=model.predict(xgb.DMatrix(project(x,r['features'])),pred_contribs=True)
            np.testing.assert_allclose(sv.sum(1),z-q,atol=1.e-5)
            best=np.argmax(abs(sv[:,:-1]),axis=1)
            result.update(top_feature=np.asarray(r['features'])[best].tolist(),contribution=sv[np.arange(len(v)),best])
        yield h,result
def simulate(p,v,seed,paths=6):
    """Resample each printing's own daily returns in short, centered blocks."""
    log=np.log(p[-31:,v])
    changes=np.diff(log,axis=0)
    changes-=changes.mean(0)
    rng=np.random.default_rng(seed)
    cols=dict(variant=v)
    for i in range(paths):
        start=rng.integers(0,28,size=(10,len(v)))
        r=changes[(start[:,None,:]+np.arange(3)[None,:,None]).reshape(30,len(v)),np.arange(len(v))]
        cols['path'+str(i)]=pa.array(np.exp(log[-1]+np.cumsum(r,axis=0)).T.tolist())
    return pa.table(cols)
def forecast(db,version):
    with job(db,'forecast') as log:
        build=latest(db)
        asof=utc()
        dest=ROOT/'models'/version
        manifest=read(dest/'manifest.json')
        if manifest['code']!=signature():raise ValueError('New code requires its own version')
        signals,keys=conditions(db,build,asof,len(read_variants()))
        info=hashbytes(json.dumps(keys).encode())
        if db.execute('SELECT 1 FROM releases WHERE origin=? AND model=? AND info=?',(build['day'],version,info)).fetchone():
            log.append('Already recorded')
            return
        with job(db,'features') as note:
            build,p=market(db)
            days=[add('2024-02-08',t) for t in range(len(p))]
            meta,*_=load_meta(p.shape[1])
            panel=SimpleNamespace(prices=p,dates=days,product=np.array([int(v['product_id']) for v in meta]))
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                f,_=finance(panel,Path(tmp)/'financial.npy')
                v=np.flatnonzero(f[-1,:,-1])
                x=build_features(p,f,days,Path(tmp)/'latest.npy',signals,v)
                del f
            note.append(str(len(v))+' live printings')
        seed=SEED+ordinal(build['day'])
        meta=dict(trained=manifest['trained'],development_cutoff=manifest['last_training_date'],code=manifest['code'],
                  calibration='October–December 2025 held forward in development',feature_time=asof,verified_events=keys,
                  archival_event_file_hashes=[hashbytes(Path(name).read_bytes()) for name in ['events.json','events_final.json']],
                  simulation_seed=seed,feature_digest=hashbytes(x.tobytes()),status='experimental',
                  study_dataset=read('study.lock.json')['design']['dataset'],model_digest=hashbytes((dest/'manifest.json').read_bytes()))
        run=publish(db,build,version,info,frames(dest,x,v,p[-1,v],manifest),meta,simulate(p,v,seed))
        log.append(run)
def build_features(p,f,days,path,signals,v):
    d=build(p,f,days,path,True,signals)
    x=np.array(d[0,v]);del d
    return x
def read_variants():
    with Path('data/final/variants.csv').open(encoding='utf8') as f:return list(csv.DictReader(f))
if __name__=='__main__':
    with closing(connect()) as db:
        version=train(db)
        forecast(db,version)
