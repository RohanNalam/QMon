"""Check the daily build before synchronization. Cache each response only once."""
from .core import *
from ingest import items,money
from contextlib import closing
import csv
BASE='https://tcgcsv.com'
def sync(db):
    with job(db,'market') as log:
        prior=db.execute('SELECT stamp FROM builds ORDER BY stamp DESC LIMIT 1').fetchone()
        stamp=fetch(db,'tcgcsv',BASE+'/last-updated.txt',256).decode().strip()
        day=dt.datetime.fromisoformat(stamp).astimezone(UTC).date()
        print('Build',stamp,flush=True)
        if day>now().date():raise ValueError('Future build')
        if day<=dt.date(2026,12,16) or prior and stamp<=prior[0]:
            log.append('No newer build available '+stamp)
            return
        folder=ROOT/'raw'/str(day)
        f=folder/'build.txt'
        write_once(f,stamp.encode())
        pinned=Path('cache/catalog-build.txt')
        catalog=Path('cache/catalog')/str(day)
        use_old=pinned.exists() and pinned.read_text().strip()==stamp
        hashes={}
        def part(suffix,name,old=False):
            path=(catalog if old and use_old else folder)/name
            if not path.exists():
                if old and use_old:raise FileNotFoundError(path)
                data=fetch(db,'tcgcsv',BASE+'/tcgplayer/3/'+suffix)
                items(data)
                write_once(path,data)
                write_once(path.with_suffix('.json.sha256'),hashbytes(data).encode())
            data=path.read_bytes()
            sig=path.with_suffix('.json.sha256')
            if sig.exists() and hashbytes(data)!=sig.read_text().strip():raise ValueError('Checksum mismatch')
            hashes[suffix]=hashbytes(data)
            return items(data)
        with (Path('data/final/variants.csv')).open(encoding='utf8') as handle:
            index={(int(r['product_id']),r['printing']):(int(r['variant']),int(r['group_id'])) for r in csv.DictReader(handle)}
        result=[];total=0; seen=set()
        groups=part('groups','groups.json',True)
        if len(groups)<180:raise ValueError('Unexpected category coverage')
        with job(db,'catalog') as status:
            products={}
            for g in groups:
                gid=int(g['groupId'])
                if g['categoryId']!=3:raise ValueError('Category mismatch')
                for product in part(f'{gid}/products',f'{gid}.json',True):
                    pid=product['productId']
                    if product['groupId']!=gid or pid in products:raise ValueError('Ambiguous catalog')
                    products[pid]=gid
            status.append(f'{len(products)} products in {len(groups)} groups')
        for i,g in enumerate(groups):
            gid=int(g['groupId'])
            for r in part(f'{gid}/prices',f'{gid}-prices.json'):
                total+=1
                k=r['productId'],r.get('subTypeName') or 'Unknown'
                if k in seen:raise ValueError('Duplicate price')
                seen.add(k)
                if k not in index or products.get(k[0])!=gid or index[k][1]!=gid:continue
                price=money(r.get('marketPrice'))
                if price:result.append((str(day),index[k][0],*k,price))
            if i%40==0:print(i,len(result),flush=True)
        if len(result)<12000:raise ValueError('Implausible daily coverage')
        manifest=dict(stamp=stamp,source=BASE,files=hashes,category=3)
        put(folder/'manifest.json',manifest)
        dataset=hashbytes((folder/'manifest.json').read_bytes())
        with db:
            db.execute('INSERT INTO builds VALUES(?,?,?,?,?,?,?)',(str(day),stamp,utc(),dataset,total,len(result),BASE))
            db.executemany('INSERT INTO observations VALUES(?,?,?,?,?)',result)
        log.append(f'{stamp} {len(result)} prices {dataset}')
        print(log,flush=True)
if __name__=='__main__':
    with closing(connect()) as db:sync(db)
