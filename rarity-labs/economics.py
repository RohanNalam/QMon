"""Private, hypothetical reference-price stress tests. No order execution."""
import numpy as np
from panel import export_csv
from study_lock import development
from compare import RESULT,read

SCENARIOS={'low':(.05,.01,1.,0,1),'central':(.10,.02,1.5,3,4),'stress':(.15,.05,3.,7,8)}
STRATEGIES=('Cash','Fixed','Momentum','OU','LightGBM','XGB','XGB_full','RHM','RHM_net')
CAPITAL=1000.
SEED=121726


def choose(strategy,table,valid,fee,spread,shipping):
    n=table.num_rows
    if strategy=='Cash':
        return []
    if strategy in ('Fixed','BuyHold','Immediate'):
        score=np.random.default_rng(SEED+int(table['day'][0].as_py())).random(n)
    elif strategy=='Momentum':
        score=table['Drift30'].to_numpy()
    else:
        name='RHM' if strategy=='RHM_net' else strategy
        score=table[name].to_numpy()
    if strategy=='RHM_net':
        price=table['price'].to_numpy()
        valid=valid & (price*np.exp(score)*(1-spread)*(1-fee)-shipping>price*(1+spread))
    return np.argsort(-np.where(valid,score,-np.inf),kind='stable')[:valid.sum()]


def run_economics(p,file,out):
    trades=[]
    summaries=[]
    for cost,(fee,spread,shipping,delay,min_changes) in SCENARIOS.items():
        period=8+delay
        for name in (*STRATEGIES,'BuyHold','Immediate'):
            cash=CAPITAL
            positions=exits_failed=skips=cycles=0
            peak=cash
            drawdown=0.
            for k in range(0,file.num_row_groups,period):
                raw=file.read_row_group(k)
                t=raw['day'][0].as_py()
                buy=t+1
                sell=buy+7+delay
                if sell>=len(p.dates):
                    break
                if name=='BuyHold':
                    sell=len(p.dates)-1
                if name=='Immediate':
                    sell=buy+1+delay
                cycles+=1
                now=raw['price'].to_numpy()
                mask=(now>=1.)&(now<=95.)&(raw['changes'].to_numpy()>=min_changes)
                order=choose(name,raw,mask,fee,spread,shipping)
                # Freeze at most ten distinct products before observing fills.
                seen=set()
                basket=[]
                for i in order:
                    v=int(raw['variant'][int(i)].as_py())
                    if p.product[v] in seen:
                        continue
                    basket.append(v)
                    seen.add(p.product[v])
                    if len(basket)==10:
                        break
                proceeds=0.
                limit=min(100.,cash/10.)
                for v in basket:
                    entry=p.prices[buy,v]*(1+spread)
                    if not np.isfinite(entry) or entry>limit or entry>cash:
                        skips+=1
                        continue
                    cash-=entry
                    positions+=1
                    exit_quote=p.prices[sell,v]
                    if not np.isfinite(exit_quote):
                        exits_failed+=1
                        recovered=0.
                    else:
                        recovered=max(0.,exit_quote*(1-spread)*(1-fee)-shipping)
                    proceeds+=recovered
                    trades.append(dict(cost=cost,policy=name,signal=p.dates[t],buy=p.dates[buy],
                        exit=p.dates[sell],product=int(p.product[v]),printing=p.printing[v],
                        paid=entry,recovered=recovered,exit_missing=not np.isfinite(exit_quote)))
                cash+=proceeds
                peak=max(peak,cash)
                drawdown=max(drawdown,1-cash/peak)
                if name in ('BuyHold','Immediate'):
                    break
            summaries.append(dict(scenario=cost,policy=name,rounds=cycles,positions=positions,
                skipped=skips,missing_sales=exits_failed,terminal_usd=cash,net_return=cash/CAPITAL-1,
                cycle_drawdown=drawdown,fee=fee,one_way_spread=spread,shipping_usd=shipping,
                extra_days=delay,min_prior_changes=min_changes))
    export_csv(out/'simulation.csv',summaries)
    export_csv(out/'trades.csv',trades)
    return summaries


if __name__=='__main__':
    file,_=read(7)
    for row in run_economics(development(),file,RESULT):
        if row['scenario']=='central':
            print(row['policy'],row['positions'],round(row['net_return'],4))
