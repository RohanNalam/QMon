"""Small-sample research primitives only, no access to the frozen experiment."""
import numpy as np


def neighbors(products, tags, past_returns, i, k=10):
    """Return a sparse row for each relation. Caller must supply data through t-1 only."""
    result={}
    for layer,groups in tags.items():
        row={}
        for j,values in enumerate(groups):
            if products[i]==products[j] or not groups[i] or not values:
                continue
            common=groups[i] & values
            if common:
                row[j]=len(common)/len(groups[i] | values)
        result[layer]=row
    x=past_returns[-180:,i]
    edges={}
    for j,y in enumerate(past_returns[-180:].T):
        if products[i]==products[j]:
            continue
        ok=np.isfinite(x)&np.isfinite(y)
        n=ok.sum()
        if n>=90 and x[ok].std()>0 and y[ok].std()>0:
            score=np.corrcoef(x[ok],y[ok])[0,1]*n/(n+60)
            if score>0:
                edges[j]=score
    result['correlation']=dict(sorted(edges.items(),key=lambda p:(-p[1],p[0]))[:k])
    return {key:{j:x/sum(row.values()) for j,x in row.items()} for key,row in result.items()}


def pulse(impulse,prior,layers,weights,rho=2**(-1/7),alpha=.5):
    if not (0<=rho<1 and 0<=alpha<=1 and len(layers)==len(weights)
            and np.isclose(sum(weights),1) and min(weights)>=0):
        raise ValueError('Unstable propagation')
    if any(not np.isfinite(w).all() or (w<0).any() or (w.sum(axis=1)>1+1e-10).any() for w in layers):
        raise ValueError('Layer must be nonnegative with row sums at most one')
    return impulse+rho*((1-alpha)*prior+alpha*sum(p*(w@prior) for w,p in zip(layers,weights)))


def residual_fit(features,y,anchor,trained_through,origin,target,cutoff):
    if not np.all((trained_through<origin)&(origin<target)&(target<cutoff)):
        raise ValueError('Every residual must be out of fold and observed before fitting')
    x=np.column_stack([np.ones(len(y)),features])
    penalty=np.eye(x.shape[1])*.01*len(y)
    penalty[0,0]=0.
    return np.linalg.solve(x.T@x+penalty,x.T@(y-anchor))


def attention(mentions,as_of):
    """Rows of (unique identifier, exact card, score or None, available time)."""
    by_card={}
    for doc,card,score,when in sorted(mentions,key=lambda r:r[3]):
        if card and when<=as_of:
            by_card.setdefault(card,{}).setdefault(doc,score)
    def summary(values):
        scores=[v for v in values if v is not None]
        return len(values),float(np.mean(scores)) if scores else None
    return {k:summary(v.values()) for k,v in by_card.items()}
