"""Replay saved executions and check every paid and recovered dollar against the archive."""
from .base import *
from collections import defaultdict
def audit():
    plan=check()
    p=np.load(O/'panel.npy',mmap_mode='r')
    price=lambda day,j:p[(dt.date.fromisoformat(day)-dt.date(2024,2,8)).days,j]
    curves=[];totals=[]
    for name,folder in [('validation',V),('test',A)]:
        flows=defaultdict(list)
        for r in rows(folder/'trades.csv'):
            policy=r['policy'];scenario=r['cost']
            fee,spread,ship,lag,changes=plan['simulation'][scenario]
            v=ids[int(r['product']),r['printing']]
            enter=price(r['buy'],v);exit=price(r['exit'],v)
            assert dt.date.fromisoformat(r['buy'])-dt.date.fromisoformat(r['signal'])==dt.timedelta(days=1)
            assert 1<=price(r['signal'],v)<=95
            if policy!='BuyHold':
                assert dt.date.fromisoformat(r['exit'])-dt.date.fromisoformat(r['buy'])==dt.timedelta(days=(1 if policy=='Immediate' else 7)+lag)
            cost=enter*(1+spread)
            gross=exit*(1-spread)*(1-fee)-ship if np.isfinite(exit) else 0
            net=max(0,gross)
            np.testing.assert_allclose([cost,net],[float(r['paid']),float(r['recovered'])])
            flows[scenario,policy,r['signal']].append((r,cost,net))
        for r in rows(folder/'simulation.csv'):
            policy=r['policy'];scenario=r['scenario']
            cash=peak=1000.;worst=0.;positions=missing=0
            for k,basket in sorted(flows.items()):
                if k[:2]!=(scenario,policy):continue
                assert len(set(z['product'] for z,_,_ in basket))==len(basket)<=10
                assert max(x for _,x,_ in basket)<=min(cash/10,100.)+1e-8
                positions+=len(basket)
                missing+=sum(z['exit_missing']=='True' for z,_,_ in basket)
                cash+=sum(y-x for _,x,y in basket)
                peak=max(peak,cash);worst=max(worst,1-cash/peak)
                curves.append(dict(split=name,scenario=scenario,policy=policy,day=basket[0][0]['exit'],cash=cash))
            np.testing.assert_allclose([positions,missing,cash,worst,cash/1000-1],[float(r[k]) for k in ['positions','missing_sales','terminal_usd','cycle_drawdown','net_return']],atol=1e-8)
            totals.append(dict(split=name,scenario=scenario,policy=policy,positions=positions,missing=missing,cash=cash,drawdown=worst))
    write(O/'simulation.csv',totals);write(O/'equity.csv',curves)
    print(len(totals),'policies,',sum(r['positions'] for r in totals),'positions')
    d=rows(A/'market_indices.csv')
    g=w=100.
    for t in range(len(d)):
        if t:
            x,y=p[t-1],p[t];ok=np.isfinite(x)&np.isfinite(y)
            g*=np.exp(np.mean(np.log(y[ok])-np.log(x[ok])))
            w*=y[ok].sum()/x[ok].sum()
        np.testing.assert_allclose([g,w],[float(d[t]['geometric']),float(d[t]['price_weighted'])],rtol=1e-10)
    print('Indices',g,w)
if __name__=='__main__':audit()
