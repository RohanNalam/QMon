"""Direct horizon forecasts. Fitting routines never access SQLite or future rows."""
import numpy as np
from scipy.optimize import minimize
from sklearn.linear_model import Ridge, LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor
from lightgbm import LGBMRegressor
from financial import NAMES
from network import GRAPH,EVENT,PROP,COLUMNS

SEED=20261217
F=NAMES[:-1]
ALL=F+COLUMNS+['kalman','jump_mean','gbm','ou_gap']
IDX={k:i for i,k in enumerate(ALL)}
MARKET=['beta60','market7','market30','excess7']
LOCAL=[k for k in F if k not in MARKET]
TREES={'XGB':F,'XGB_graph':F+GRAPH,'XGB_events':F+EVENT,
       'XGB_direct_graph':F+GRAPH+EVENT,'XGB_full':F+GRAPH+EVENT+PROP,
       'XGB_shuffled':F+['permuted_name7'],'XGB_name':F+['name7'],
       'XGB_local':LOCAL}
# Ablations substitute a refitted component while holding the convex weights fixed.
MIX=['Persistence','Ridge','OU','LightGBM','XGB_full']
SUB={'RHM_no_graph':'XGB_events','RHM_no_events':'XGB_graph',
     'RHM_no_spread':'XGB_direct_graph','RHM_price':'XGB'}
ROUNDS=40


def matrix(p,x,g,t,ids):
    history=np.log(p[t-30:t+1,ids])
    daily=np.diff(history,axis=0)
    level=history[0].copy()
    # Steady-state local level filter with process/measurement variance ratio 1/2.
    for obs in history[1:]:
        level+=.5*(obs-level)
    sd=daily.std(0)
    jump=np.abs(daily)>np.maximum(3*sd,.08)
    clean=np.where(jump,0.,daily)
    n=np.maximum(1,(~jump).sum(0))
    diffusion_var=np.maximum(0.,(clean*clean).sum(0)/n-(clean.sum(0)/n)**2)
    jump_log=(daily*jump).mean(0)-.5*diffusion_var
    out=np.column_stack((x[t,ids,:-1],g[t,ids],level-history[-1],jump_log,
                         daily.mean(0)+.5*sd**2,history[-30:].mean(0)-history[-1]))
    if not np.isfinite(out).all():
        raise ValueError('Invalid input')
    return out.astype('f4')


def cols(data,names):
    return np.ascontiguousarray(data[:,[IDX[n] for n in names]])


class Fit:
    def __init__(self,X,y,h):
        self.h=h
        self.models={}
        for key,names,model in [
                ('Linear',F,LinearRegression()),
                ('Ridge',F,make_pipeline(StandardScaler(),Ridge(alpha=.01*len(y)))),
                ('AR', ['r1'],LinearRegression()),
                ('Graph', GRAPH,make_pipeline(StandardScaler(),Ridge(alpha=.01*len(y)))),
                ('LightGBM',F,LGBMRegressor(n_estimators=ROUNDS,max_depth=4,num_leaves=12,
                            min_child_samples=120,learning_rate=.07,objective='huber',alpha=.05,
                            random_state=SEED,n_jobs=2,verbosity=-1,force_col_wise=True,
                            deterministic=True))]:
            model.fit(cols(X,names),y)
            self.models[key]=(model,names)
        # Conditional OU reversion fraction estimated separately per horizon.
        gap=X[:,IDX['ou_gap']].astype('f8')
        self.reversion=np.clip((gap@y)/max(1e-12,gap@gap),0.,1.)
        for key,names in TREES.items():
            model=XGBRegressor(objective='reg:absoluteerror',tree_method='hist',
                max_depth=4,n_estimators=ROUNDS,learning_rate=.10,n_jobs=2,
                min_child_weight=120,random_state=SEED,base_score=0.,max_bin=96)
            model.fit(cols(X,names),y)
            self.models[key]=(model,names)

    def predict(self,X):
        h=self.h
        def f(name):
            return X[:,IDX[name]].astype('f8')
        out=dict(Persistence=np.zeros(len(X)),SMA7=f('sma7_gap'),Drift30=f('r30')*h/30,
                 Market=f('beta60')*f('market30')*h/30,Kalman=f('kalman'),
                 GBM=h*f('gbm'),OU=self.reversion*f('ou_gap'),Jump=h*f('jump_mean'))
        for key,(model,names) in self.models.items():
            a=cols(X,names)
            if key=='LightGBM':
                pred=model.booster_.predict(a,num_threads=2)
            else:
                pred=model.predict(a)
            out[key]=pred.astype('f8')
        return out


def weights(out,y,days):
    A=np.column_stack([out[k] for k in MIX])
    n=A.shape[1]
    prior=np.ones(n)/n
    weight=1./np.bincount(days)[days]
    weight/=weight.sum()
    # Small fixed L2 penalty stabilizes weights of near-identical forecasts.
    def objective(w):
        r=A@w-y
        return (abs(r)@weight + 1.e-4*np.sum((w-prior)**2),
                A.T@(weight*np.sign(r)) + 2.e-4*(w-prior))
    fit=minimize(objective,prior,jac=True,method='SLSQP',bounds=[(0,1)]*n,
        constraints=[dict(type='eq',fun=lambda w:w.sum()-1)],options=dict(ftol=1.e-10,maxiter=300))
    if not fit.success:
        raise ValueError(fit.message)
    return fit.x/fit.x.sum()


def combine(out,w):
    core=sum(a*out[k] for a,k in zip(w[:-1],MIX[:-1]))
    out['RHM']=core+w[-1]*out[MIX[-1]]
    for k,name in SUB.items():
        out[k]=core+w[-1]*out[name]
    return out


def scale(X,h):
    return np.maximum(.01,X[:,IDX['sigma30']].astype(float)*np.sqrt(h))


def calibrate(pred,y,X,h):
    errors=np.abs(pred-y)/scale(X,h)
    n=len(errors)
    return float(np.sort(errors)[min(n-1,int(np.ceil(.8*(n+1)))-1)])
