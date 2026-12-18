"""Check the already-released evaluation. This file does not fit or select models."""
import csv
import json
from contextlib import closing
import datetime as dt
import sqlite3
import numpy as np
import pyarrow.parquet as pq
from confirmatory import FINAL,LOCK,check_plan
from compare import META
from download import digest,utc
from panel import DB,START,END,TEST,HORIZONS,save_json


def verify():
    check_plan()
    receipt=json.loads((FINAL/'completed.json').read_bytes())
    assert receipt['scores']==digest((FINAL/'results.csv').read_bytes())
    assert receipt['lock']==digest(LOCK.read_bytes())
    with (FINAL/'results.csv').open() as f:
        rows=list(csv.DictReader(f))
    with (FINAL/'variants.csv').open(encoding='utf8') as f:
        ids=list(csv.DictReader(f))
    totals={}
    checks=0
    models=0
    with closing(sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True)) as db:
        def quote(day,key):
            item=ids[key]
            rec=db.execute("""SELECT market FROM prices WHERE day=? AND product_id=? AND printing=?
                AND source='TCGCSV historical archive'""",
                (str(START+dt.timedelta(days=int(day))),int(item['product_id']),item['printing'])).fetchone()
            return float(rec[0]) if rec and rec[0] else np.nan
        for h in HORIZONS:
            path=FINAL/f'test_{h}d.parquet'
            m=json.loads(path.with_suffix('.json').read_bytes())
            assert digest(path.read_bytes())==m['sha256']
            assert all(r['train_through']<r['start']<=r['end']<r['last_target']<=str(END) for r in m['folds'])
            file=pq.ParquetFile(path)
            assert file.num_row_groups==(END-TEST).days+1-h
            names=[k for k in file.schema.names if k not in META]
            models=len(names)
            assert set(names)=={r['model'] for r in rows if int(r['horizon'])==h}
            mae={k:0. for k in names}
            count=0
            for i in range(file.num_row_groups):
                tab=file.read_row_group(i)
                t=(TEST-START).days+i
                assert np.all(tab['day'].to_numpy()==t) and np.all(tab['target_day'].to_numpy()==t+h)
                keys=tab['variant'].to_numpy()
                assert len(set(keys))==len(keys)
                y=tab['actual'].to_numpy()
                p=tab['price'].to_numpy()
                for j in (0,len(keys)//2,len(keys)-1):
                    idx=keys[j]
                    np.testing.assert_equal(quote(t,idx),p[j])
                    np.testing.assert_equal(quote(t+h,idx),y[j])
                    checks+=1
                usable=np.isfinite(y)
                count+=int(usable.sum())
                truth=np.log(y[usable])-np.log(p[usable])
                for name in names:
                    pred=tab[name].to_numpy()
                    assert np.isfinite(pred).all()
                    mae[name]+=np.mean(np.abs(truth-pred[usable]))
            assert count==m['scored']
            for row in rows:
                if int(row['horizon'])==h:
                    assert int(row['scored'])==count
                    np.testing.assert_allclose(mae[row['model']]/file.num_row_groups,float(row['log_mae']),rtol=1e-10)
            totals[h]=count
            live=pq.read_table(FINAL/f'latest_{h}d.parquet')
            assert m['as_of']==str(END) and m['target']==str(END+dt.timedelta(days=h))
            assert np.all(live['lower80'].to_numpy()<=live['RHM'].to_numpy())
            assert np.all(live['upper80'].to_numpy()>=live['RHM'].to_numpy())
            print('Verified',h,count,flush=True)
    report=dict(verified_utc=utc(),models=models,matched_pairs=totals,quote_pairs_checked=checks,
                all_daily_losses_reproduced=True,all_fit_dates_purged=True,lock=receipt['lock'])
    save_json(FINAL/'verification.json',report)
    print(report)


if __name__=='__main__':
    verify()
