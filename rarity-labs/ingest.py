#!/usr/bin/env python3
"""Private research importer. Review all upstream rights before redistribution."""
import argparse, collections, csv, datetime as dt, hashlib, json, pathlib, re, sqlite3, tempfile, time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import py7zr, math

ROOT = 'https://tcgcsv.com'
UA = 'RarityLabsResearch/0.1'
START = dt.date(2024,2,8)
P = pathlib.Path
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sets(group_id INTEGER PRIMARY KEY,name TEXT,release_date TEXT);
CREATE TABLE IF NOT EXISTS cards(product_id INTEGER PRIMARY KEY,group_id INTEGER NOT NULL REFERENCES sets,
 name TEXT NOT NULL,number TEXT,rarity TEXT,url TEXT,catalog_observed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prices(day TEXT NOT NULL,product_id INTEGER NOT NULL REFERENCES cards,
 printing TEXT NOT NULL,market REAL,low REAL,mid REAL,high REAL,direct_low REAL,source TEXT NOT NULL,
 PRIMARY KEY(day,product_id,printing,source));
CREATE TABLE IF NOT EXISTS imports(day TEXT, group_id INTEGER, source TEXT, status TEXT,
 rows INTEGER, unmatched INTEGER, sha256 TEXT, PRIMARY KEY(day,group_id,source));
CREATE INDEX IF NOT EXISTS price_card_day ON prices(product_id,day);
CREATE VIEW IF NOT EXISTS research_prices AS
 SELECT p.*,c.name,c.number,c.rarity,c.group_id,s.name AS set_name FROM prices p
 JOIN cards c USING(product_id) JOIN sets s USING(group_id)
 WHERE c.rarity IS NOT NULL AND lower(c.rarity) NOT IN ('common','uncommon','code card','energy')
 AND (lower(c.rarity) NOT IN ('rare') OR lower(p.printing) LIKE '%holo%');
"""
def fetch(url, dest=None):
    if dest and dest.exists(): return dest.read_bytes()
    for i in range(3):
        try:
            with urlopen(Request(url,headers={'User-Agent':UA}),timeout=60) as r: b=r.read()
            if dest:
                dest.parent.mkdir(parents=True,exist_ok=True)
                tmp=dest.with_suffix(dest.suffix+'.partial')
                tmp.write_bytes(b);tmp.replace(dest)
            time.sleep(.15)
            return b
        except HTTPError as e:
            if e.code==404 or e.code==403: raise
            if i==2: raise
            time.sleep(2**i)
        except OSError:
            if i==2: raise
            time.sleep(2**i)
def items(blob):
    d=json.loads(blob)
    if d.get('success') is not True or d.get('errors') or not isinstance(d.get('results'),list) or d.get('totalItems',len(d['results']))!=len(d['results']): raise ValueError('Invalid source response')
    return d['results']
def day_range(a,b):
    while a<=b:
        yield a.isoformat();a+=dt.timedelta(days=1)
def money(v):
    if v is None: return None
    if not isinstance(v,(float,int)) or isinstance(v,bool) or not math.isfinite(v) or v<0: raise ValueError(f'Invalid price {v}')
    return v
def catalog(db, cache, groups):
    stamp=fetch(ROOT+'/last-updated.txt').decode().strip()
    builds=cache/'catalog'/stamp[:10]
    gs=items(fetch(ROOT+'/tcgplayer/3/groups',builds/'groups.json'))
    chosen=[x for x in gs if not groups or x['groupId'] in groups]
    if groups-set(x['groupId'] for x in chosen): raise ValueError('Unknown group ID')
    for g in chosen:
        gid=g['groupId']
        db.execute('INSERT OR REPLACE INTO sets VALUES(?,?,?)',(gid,g['name'],g.get('publishedOn')))
        data=items(fetch(f'{ROOT}/tcgplayer/3/{gid}/products',builds/f'{gid}.json'))
        for x in data:
            m={a['name']:a.get('value') for a in (x.get('extendedData') or [])}
            if not m.get('Number') or not m.get('Rarity') or m['Rarity'].lower()=='code card': continue
            db.execute("""INSERT INTO cards VALUES(?,?,?,?,?,?,?) ON CONFLICT(product_id) DO UPDATE SET
                group_id=excluded.group_id,name=excluded.name,number=excluded.number,rarity=excluded.rarity,
                url=excluded.url,catalog_observed_at=excluded.catalog_observed_at""",
                (x['productId'],gid,x['name'],m['Number'],m['Rarity'],x.get('url'),stamp))
    db.commit()
    return chosen,stamp
def import_group(db,day,gid,raw,source,rejects=None,existing=None):
    known={x[0] for x in db.execute('SELECT product_id FROM cards WHERE group_id=?',(gid,))}
    rows=items(raw); seen=set(); vals=[]; unmatched=0
    for x in rows:
        pid=x['productId']; printing=x.get('subTypeName') or 'Unknown'
        if type(pid) is not int or pid<=0 or not isinstance(printing,str) or not printing.strip():
            raise ValueError(f'Invalid identifier {pid} {printing}')
        k=(pid,printing)
        if k in seen: raise ValueError(f'Duplicate upstream row: {day} {k}')
        seen.add(k)
        if pid not in known:
            unmatched+=1
            if rejects is not None: rejects.append((day,gid,pid,printing))
            continue
        vals.append((day,pid,printing,*[money(x.get(y)) for y in ('marketPrice','lowPrice','midPrice','highPrice','directLowPrice')],source))
    if existing is not None:
        if existing!=set(vals):
            raise ValueError(f'Price mismatch {day} {gid}')
        return
    db.executemany('INSERT INTO prices VALUES(?,?,?,?,?,?,?,?,?)',vals)
    db.execute('INSERT OR REPLACE INTO imports VALUES(?,?,?,?,?,?,?)',(day,gid,source,'ok',len(vals),unmatched,hashlib.sha256(raw).hexdigest()))
def archive(db,cache,day,groups):
    source='TCGCSV historical archive'
    remaining=[gid for gid in groups if not db.execute("SELECT 1 FROM imports WHERE day=? AND group_id=? AND source=? AND status='ok'",(day,gid,source)).fetchone()]
    if not remaining: return
    # Cache historical archives permanently; do not repeatedly download.
    path=cache/'archives'/f'prices-{day}.ppmd.7z'
    try:
        if not path.exists(): fetch(f'{ROOT}/archive/tcgplayer/{path.name}',path)
    except HTTPError as e:
        if e.code!=404: raise
        for gid in remaining: db.execute('INSERT OR REPLACE INTO imports VALUES(?,?,?,?,?,?,?)',(day,gid,source,'archive_missing',0,0,None))
        db.commit();print(day,'archive missing',flush=True);return
    with tempfile.TemporaryDirectory() as tmp, py7zr.SevenZipFile(path) as z:
        available=set(z.getnames())
        targets=[f'{day}/3/{gid}/prices' for gid in remaining]
        valid=[x for x in targets if x in available]
        if valid: z.extract(path=tmp,targets=valid)
        try:
            for gid,target in zip(remaining,targets):
                if target in available: import_group(db,day,gid,(P(tmp)/target).read_bytes(),source)
                else: db.execute('INSERT OR REPLACE INTO imports VALUES(?,?,?,?,?,?,?)',(day,gid,source,'group_missing',0,0,None))
            db.commit()
        except Exception: db.rollback();raise
    print(day,'complete',flush=True)
def daily(db,cache,gs,stamp):
    day=stamp[:10];source='TCGCSV daily snapshot'
    for g in gs:
        gid=g['groupId']
        if db.execute("SELECT 1 FROM imports WHERE day=? AND group_id=? AND source=? AND status='ok'",(day,gid,source)).fetchone():continue
        raw=fetch(f'{ROOT}/tcgplayer/3/{gid}/prices',cache/'daily'/day/f'{gid}.json')
        import_group(db,day,gid,raw,source)
    # A source build change during a long sync means day provenance is uncertain.
    if fetch(ROOT+'/last-updated.txt').decode().strip()!=stamp:
        db.rollback();raise RuntimeError('Source updated during sync; inspect cached day before retrying')
    db.commit()
def report(db,output):
    result={}
    for name,q in {
        'sets':'SELECT count(*) FROM sets','catalog_cards':'SELECT count(*) FROM cards',
        'all_price_rows':'SELECT count(*) FROM prices','rare_research_rows':'SELECT count(*) FROM research_prices',
        'rare_non_null_market_rows':'SELECT count(*) FROM research_prices WHERE market IS NOT NULL',
        'rare_unique_cards':'SELECT count(DISTINCT product_id) FROM research_prices',
        'date_range':'SELECT min(day),max(day),count(DISTINCT day) FROM prices',
        'coverage_by_status':'SELECT status,count(*),sum(rows),sum(unmatched) FROM imports GROUP BY status',
        'rarity_counts':'SELECT rarity,count(DISTINCT product_id) FROM research_prices GROUP BY rarity ORDER BY rarity'
    }.items():result[name]=db.execute(q).fetchall()
    output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
def export(db,out):
    cur=db.execute("""SELECT * FROM research_prices ORDER BY product_id,printing,day,source""")
    with out.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow([x[0] for x in cur.description]);w.writerows(cur)
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['backfill','daily','audit','export'])
    p.add_argument('--db',type=P,default=P('data/rarity.sqlite'));p.add_argument('--cache',type=P,default=P('cache'))
    p.add_argument('--groups',nargs='*',type=int,default=[]);p.add_argument('--start',type=dt.date.fromisoformat,default=START)
    p.add_argument('--end',type=dt.date.fromisoformat,default=dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=1))
    args=p.parse_args()
    if args.db.resolve() in {P('pilot.sqlite').resolve(),P('data/history.sqlite').resolve()}:
        p.error('Protected database. Use verify_pilot.py or audit_history.py.')
    args.db.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(args.db);db.executescript(SCHEMA)
    if args.mode in ('backfill','daily'):
        if args.mode=='backfill' and (args.start<START or args.start>args.end):p.error('Invalid date window; archive starts 2024-02-08')
        groups,stamp=catalog(db,args.cache,set(args.groups))
        if args.mode=='backfill':
            for day in day_range(args.start,args.end):archive(db,args.cache,day,[x['groupId'] for x in groups])
        else:daily(db,args.cache,groups,stamp)
    if args.mode=='export': export(db,args.db.with_suffix('.csv'))
    else:report(db,args.db.with_suffix('.audit.json'))
    db.close()
if __name__=='__main__':main()

