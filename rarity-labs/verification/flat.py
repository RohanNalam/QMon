from .base import *
from scipy.stats import spearmanr
from server import Archive
from contextlib import closing

def run():
    plan=check()
    s=Archive()
    fin=np.load(A/'financial.npy',mmap_mode='r')
    with closing(connect()) as db:
        last={(pid,pr):p for pid,pr,p in db.execute("SELECT product_id,printing,market FROM prices WHERE day='2026-12-16' AND source='TCGCSV historical archive'")}
    out=[];profiles=[];short=[];backend=0
    for h,meta,tab,lookup in s.snapshots:
        t=tab.to_pydict()
        idx=np.array(t['variant'])
        assert len(lookup)==len(idx)==len(set(idx))
        assert np.array_equal(idx,np.flatnonzero(fin[-1,:,-1]))
        base=np.array(t['price'])
        assert all(last[s.products[v]['product'],s.products[v]['printing']]==x for v,x in zip(idx,base))
        sigma=fin[-1,idx,8].astype(float)
        vol=fin[-1,idx,14]
        for k in ['RHM','XGB_full','XGB','Ridge','LightGBM','OU','Persistence']:
            p=np.array(t[k])
            if k=='RHM':
                profiles.append(p)
                w=plan['parameters'][str(h)]['weights']
                np.testing.assert_allclose(p,np.array(w)@np.stack([t[j] for j in ['Persistence','Ridge','OU','LightGBM','XGB_full']]),atol=1e-12)
                for i in range(0,len(idx),100):
                    pred=s.forecasts(int(idx[i]))[H.index(h)]
                    assert pred['base']==base[i] and abs(pred['values'][k]/base[i]-np.exp(p[i]))<1e-10
                    backend+=1
            d=np.expm1(p)
            item=dict(h=h,model=k,n=len(idx),exact_zero=np.mean(p==0),zero_1e12=np.mean(abs(p)<=1.e-12),within_01pct=np.mean(abs(d)<=.001),
                      within_1pct=np.mean(abs(d)<=.01),same_cent=np.mean(np.round(base*np.exp(p),2)==np.round(base,2)),
                      log_variance=np.var(p),log_sd=np.std(p),p05=np.percentile(d,5),p50=np.median(d),p95=np.percentile(d,95),
                      distinct=len(np.unique(p)),abs_vol_rho=float(spearmanr(abs(p),sigma).statistic) if p.std() else None,
                      mean_abs_active=np.mean(abs(p[vol>=10])),mean_abs_stale=np.mean(abs(p[vol==0])) if np.any(vol==0) else None)
            out.append(item)
            if k=='RHM':
                short.append(dict(days=h,zero=f"{item['zero_1e12']:.2%}",within_01=f"{item['within_01pct']:.2%}",within_1=f"{item['within_1pct']:.2%}",
                                  same_cent=f"{item['same_cent']:.2%}",sd=f"{p.std():.6f}",p05=f"{item['p05']:.2%}",p95=f"{item['p95']:.2%}",rho=f"{item['abs_vol_rho']:.3f}"))
    for v in [int(idx[0]),int(idx[-1]),s.default,4606]:
        rec=s.card(v)
        assert rec['card']['id']==v and rec['forecasts']==s.forecasts(v)
    u,c=np.unique(np.round(np.stack(profiles).T,10),axis=0,return_counts=True)
    write(O/'dispersion.csv',out)
    txt=f"""# Why the existing projections look flat

Audit before v2 development. Snapshot as of 2026-12-16. The cases are {len(idx):,} eligible printing IDs per horizon. These projections were generated on December 18 UTC. They are separate from the historical scores. The 1-day target had passed.

{mdtable(short)}

Zero uses |log return| ≤ 1e−12. Within_01 and within_1 denote absolute simple changes ≤0.1% and ≤1%. Same_cent compares rounded USD prices. SD is the population standard deviation of predicted log returns, p05 and p95 are simple-return percentiles and rho is the cross-sectional Spearman association between absolute predicted log return and trailing 30-day daily volatility. See dispersion.csv for exact zeros, variances, unique outputs and stale versus active diagnostics.

There were {len(u):,} distinct five-point log-return profiles at ten decimals. The most common appeared {max(c):,} times. There were {int((vol==0).sum()):,} printings with zero price changes over the last 30 days and {int((vol<4).sum()):,} with fewer than four. Repeated predictions can reflect shared tree leaves. Equal dollar prices alone would be a poor collision diagnostic.

## Findings against the twelve proposed mechanisms

1. Weighting matters at 1d, where persistence gets 50.07%. At 3, 7 and 14 days XGB_full alone carries effectively all weight. At 30d its share is 98.78%. All five stored mixtures were independently reconstructed.
2. The distribution above measures near-zero returns directly. See historical-dispersion.csv for the parallel realized and predicted comparison on archived eligible outcomes.
3. Each horizon has unique variant indices. No shared global prediction vector is returned for all cards.
4. Archive.card caches by instance and variant. Forecasts use a separate lookup per horizon. Four API cases, including SWSH261 and variant 4606, passed cache resolution.
5. Every available base amount matched SQLite for the specified product and finish. The set of identifiers matched the eligibility column for every horizon. Catalog identity itself can still have retrospective errors.
6. The API multiplies each card’s quote by exp(log return). Checked {backend} API conversions directly. Display rounding hides small changes. The precision loss in the table is measured before formatting.
7. The model uses financial inputs, name and expansion signals and retrospective events. Explicit artist, validated species, rarity, card age and demand features are missing from the main price learner.
8. Depth 4, 40 rounds and minimum child weight 120 can pool dissimilar cards. The extent of over-regularization cannot be identified from one fitted configuration.
9. web/chart.js uses straight segments joining the anchor and five forecast horizons. There are no intermediate model estimates. Archive values must remain exact.
10. Absolute loss favors conditional medians. With frequent unchanged observations an estimate near zero can minimize error. This does not imply negligible risk.
11. Stale quotes compress measured variation. Source updates and actual sales cannot be distinguished. The volatility relationship is descriptive.
12. server.py loads five fixed Parquet snapshots. The previous application does not refresh the market or consume the daily GDELT data. No prospective skill was established.

## Research status before implementation

The archive, feature tensors, 26 retrospective specifications, scores, 16 selected notices, historical simulations, local explorer and collection controls exist. The independent checks use actual artifacts. The local server serves stored estimates and has no fitted model service. The December 17 collector file contains 12 GKG samples and two document matches. It provides market news proxies only. Individual collector sentiment, live price refresh, a fitted multirelational residual model and an independently evaluated prospective study were absent. The original paper remains preliminary.
"""
    (O/'diagnosis.md').write_text(txt,encoding='utf8')
    print(mdtable(short),len(u),max(c),flush=True)

if __name__=='__main__':run()
