"""Post-hoc influence diagnostic. Primary scores and source records are read-only."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq

from baselines import MODELS
from download import digest
from history import DB
from panel import OUT, export_csv, validate_audit


def check_influence():
    audit=json.loads(DB.with_suffix('.audit.json').read_text(encoding='utf8'))
    validate_audit(audit)
    run=json.loads((OUT/'run.json').read_text(encoding='utf8'))
    path=OUT/'validation_7d.parquet'
    if digest(path.read_bytes())!=run['artifacts'][path.name] or run['dataset']!=audit['dataset_sha256']:
        raise ValueError('Unexpected prediction file or dataset')
    file=pq.ParquetFile(path)
    tab=file.read()
    ok=np.isfinite(tab['actual_usd'].to_numpy())
    day=np.repeat(np.arange(file.num_row_groups),
                  [file.metadata.row_group(i).num_rows for i in range(file.num_row_groups)])[ok]
    def field(name):
        return tab[name].to_numpy()[ok]
    v=field('variant_index')
    p=field('current_usd')
    y=field('actual_usd')
    weight=1/np.bincount(day)[day]
    influence=np.bincount(v,weights=weight*(p-y)**2)
    focus=np.argmax(influence)
    full=np.ones_like(v,dtype=bool)
    keep=v!=focus
    k=int(np.flatnonzero(ok)[np.nonzero(~keep)[0][0]])
    record=tab.slice(k,1).to_pylist()[0]
    pid=record['product_id']
    printing=record['printing']
    with closing(sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True)) as db:
        name,num,group=db.execute("""SELECT c.name,c.number,s.name FROM cards c JOIN sets s USING(group_id)
                                      WHERE product_id=?""",(pid,)).fetchone()
    original=json.loads((OUT/'metrics.json').read_text(encoding='utf8'))
    results=[]
    for model in MODELS:
        pred=field(model+'_log_return')
        dollars=p*np.exp(pred)-y
        logerr=abs(pred-np.log(y/p))
        result=dict(model=model)
        for key,mask in [('all',full),('without_one',keep)]:
            n=np.bincount(day[mask])
            if len(n)!=file.num_row_groups or np.any(n==0):
                raise ValueError('Empty date')
            result[key+'_usd_rmse']=np.sqrt(np.mean(np.bincount(day[mask],weights=dollars[mask]**2)/n))
            result[key+'_log_mae']=np.mean(np.bincount(day[mask],weights=logerr[mask])/n)
        score=next(x for x in original if x['model']==model and x['horizon']==7)
        for metric in ('log_mae','usd_rmse'):
            if not np.isclose(result['all_'+metric],score[metric],atol=1e-12,rtol=1e-12):
                raise ValueError('Original scores did not reconcile')
        results.append(result)
    out=Path('data/diagnostics')
    out.mkdir(exist_ok=True)
    export_csv(out/'influence_7d.csv',results)
    lower,upper=p[~keep].min(),p[~keep].max()
    winner=min(results,key=lambda x:x['without_one_usd_rmse'])['model']
    report=['# How one printing affects seven-day dollar error','',
        f"The {printing} printing of {name} {num} from {group} (product {pid}) accounted for "
        f"**{influence[focus]/influence.sum():.2%} of persistence’s date-weighted mean squared dollar error**. "
        f"It contributed {int((~keep).sum()):,} of {len(v):,} scored cases. Its prices at forecast origins ranged "
        f"from USD {lower:,.2f} to USD {upper:,.2f}. The source reports reference quotes, not verified trades.",'',
        'This exploratory check selected the single printing that contributed most to persistence’s squared dollar error. '
        'The second calculation omits that printing only when scoring each model and recalculates daily means. '
        'The original forecasts, model inputs and primary sample are unchanged.','',
        '| Forecast | Dollar RMSE, all | Dollar RMSE, omitted | Log MAE, all | Log MAE, omitted |',
        '|---|---:|---:|---:|---:|']
    for r in results:
        report.append(f"| {r['model']} | {r['all_usd_rmse']:.3f} | {r['without_one_usd_rmse']:.3f} | "
                      f"{r['all_log_mae']:.6f} | {r['without_one_log_mae']:.6f} |")
    report+=['',f"{winner} had the lowest dollar RMSE in the sensitivity calculation. "
             'This is a post-hoc diagnostic. Selecting the largest contribution after scoring favors persistence '
             'in the reduced sample. Keep the full-sample comparison as the main result.','',
             '[Return to the original analysis](../analysis/report.md)']
    (out/'influence_7d.md').write_text('\n'.join(report)+'\n',encoding='utf8')


if __name__=='__main__':
    check_influence()
