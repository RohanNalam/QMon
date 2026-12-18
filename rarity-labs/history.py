"""Build an immutable historical panel from the pinned catalog and the pilot."""
import argparse
import datetime as dt
import sqlite3
import time
import traceback
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import ingest
from download import CACHE,CAT,ARCH,START,END,utc,digest
from extract import read_day
from verify_pilot import verify

DB=Path('data/history.sqlite')
SOURCE='TCGCSV historical archive'
SCHEMA=ingest.SCHEMA.replace('printing,source));','printing,source)) WITHOUT ROWID;').replace(
    'CREATE INDEX IF NOT EXISTS price_card_day ON prices(product_id,day);','')+"""
CREATE INDEX IF NOT EXISTS card_group ON cards(group_id);
CREATE TABLE IF NOT EXISTS catalog_build(stamp TEXT PRIMARY KEY, sha256 TEXT, loaded TEXT);
CREATE TABLE IF NOT EXISTS archives(day TEXT PRIMARY KEY, sha256 TEXT, groups INTEGER,
  matched INTEGER, unmatched INTEGER, extraction_seconds REAL, committed TEXT);
CREATE TABLE IF NOT EXISTS excluded(product_id INTEGER PRIMARY KEY,group_id INTEGER,reason TEXT);
CREATE TABLE IF NOT EXISTS failures(day TEXT PRIMARY KEY,observed TEXT,error TEXT);
CREATE TABLE IF NOT EXISTS unmatched(day TEXT, group_id INTEGER, product_id INTEGER,
  printing TEXT, PRIMARY KEY(day,group_id,product_id,printing)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS checked(day TEXT PRIMARY KEY REFERENCES archives, verified TEXT);
CREATE VIEW IF NOT EXISTS unmatched_reasons AS
 SELECT u.*, CASE WHEN e.reason IS NOT NULL THEN e.reason
 WHEN c.product_id IS NOT NULL THEN 'different catalog group'
 ELSE 'absent from catalog' END AS reason FROM unmatched u
 LEFT JOIN excluded e USING(product_id) LEFT JOIN cards c USING(product_id);
CREATE VIEW IF NOT EXISTS historical_prices AS
 SELECT * FROM prices WHERE source='TCGCSV historical archive';
"""

def catalog_data():
    stamp=(CACHE/'catalog-build.txt').read_text().strip()
    dt.datetime.strptime(stamp,'%Y-%m-%dT%H:%M:%S%z')
    folder=CAT/stamp[:10]
    hashes=[]
    def load(key):
        path=folder/f'{key}.json'
        raw=path.read_bytes()
        sha=digest(raw)
        check=path.with_suffix('.json.sha256')
        if check.exists() and check.read_text().strip()!=sha:
            raise ValueError(f'Catalog file changed {path}')
        hashes.append(sha)
        return ingest.items(raw)
    groups=load('groups')
    cards=[]
    excluded=[]
    for g in groups:
        gid=g['groupId']
        if g['categoryId']!=3:
            raise ValueError(gid)
        for x in load(gid):
            if x['categoryId']!=3 or x['groupId']!=gid:
                raise ValueError(x['productId'])
            m={a['name']:a.get('value') for a in x.get('extendedData') or []}
            if not m.get('Number') or not m.get('Rarity') or m['Rarity'].lower()=='code card':
                excluded.append((x['productId'],gid,'code' if (m.get('Rarity') or '').lower()=='code card' else 'missing number/rarity'))
                continue
            cards.append((x['productId'],gid,x['name'],m['Number'],m['Rarity'],x.get('url'),stamp))
    return stamp,digest(''.join(hashes).encode()),groups,cards,excluded

def initialize():
    verify()
    stamp,sha,gs,cards,excluded=catalog_data()
    DB.parent.mkdir(exist_ok=True)
    db=sqlite3.connect(DB,timeout=60)
    db.execute('PRAGMA cache_size=-131072')
    db.execute('PRAGMA synchronous=FULL')
    db.executescript(SCHEMA)
    loaded=db.execute('SELECT stamp,sha256 FROM catalog_build').fetchall()
    if not loaded:
        db.execute("ATTACH 'pilot.sqlite' AS pilot")
        with db:
            db.executemany('INSERT INTO sets VALUES(?,?,?)',[(g['groupId'],g['name'],g.get('publishedOn')) for g in gs])
            db.executemany('INSERT INTO cards VALUES(?,?,?,?,?,?,?)',cards)
            db.executemany('INSERT INTO excluded VALUES(?,?,?)',excluded)
            db.execute('INSERT INTO prices SELECT * FROM pilot.prices')
            db.execute('INSERT INTO imports SELECT * FROM pilot.imports')
            db.execute('INSERT INTO catalog_build VALUES(?,?,?)',(stamp,sha,utc()))
        db.execute('DETACH pilot')
    elif loaded!=[(stamp,sha)]:
        raise ValueError('Pinned catalog changed')
    print(utc(),'groups',len(gs),'cards',len(cards),'excluded',len(excluded),flush=True)
    return db,{x['groupId'] for x in gs}

def commit_day(db,groups,day,batch):
    sha,files,seconds=batch
    rejects=[]
    with db:
        previous_rows=defaultdict(set)
        for row in db.execute('SELECT group_id,p.* FROM historical_prices p JOIN cards USING(product_id) WHERE day=?',(day,)):
            previous_rows[row[0]].add(row[1:])
        for gid,raw in files.items():
            previous=db.execute('SELECT status,sha256 FROM imports WHERE day=? AND group_id=? AND source=?',(day,gid,SOURCE)).fetchone()
            if previous:
                if previous!=('ok',digest(raw)):
                    raise ValueError(f'Pilot conflict {day} {gid}')
                ingest.import_group(db,day,gid,raw,SOURCE,rejects,previous_rows[gid])
            else:
                ingest.import_group(db,day,gid,raw,SOURCE,rejects)
        db.executemany("INSERT OR IGNORE INTO imports VALUES(?,?,?,'group_missing',0,0,NULL)",
                       [(day,g,SOURCE) for g in groups-files.keys()])
        count,matched,unmatched=db.execute("SELECT count(*),sum(rows),sum(unmatched) FROM imports WHERE day=? AND source=? AND status='ok'",(day,SOURCE)).fetchone()
        actual=db.execute('SELECT count(*) FROM historical_prices WHERE day=?',(day,)).fetchone()[0]
        if not matched or count!=len(files) or matched!=actual or unmatched!=len(rejects):
            raise ValueError(f'Incomplete import {day}')
        db.execute('INSERT OR IGNORE INTO archives VALUES(?,?,?,?,?,?,?)',(day,sha,count,matched,unmatched,seconds,utc()))
        if db.execute('SELECT sha256,groups,matched,unmatched FROM archives WHERE day=?',(day,)).fetchone()!=(sha,count,matched,unmatched):
            raise ValueError('Inconsistent archive manifest')
        db.executemany('INSERT INTO unmatched VALUES(?,?,?,?)',rejects)
        db.execute('INSERT INTO checked VALUES(?,?)',(day,utc()))
        db.execute('DELETE FROM failures WHERE day=?',(day,))
    return matched,unmatched

def run(workers,follow,finished=None):
    db,groups=initialize()
    days=list(ingest.day_range(START,END))
    done=dict(db.execute('SELECT day,sha256 FROM archives JOIN checked USING(day)'))
    for day,sha in done.items():
        if sha!=digest((ARCH/f'prices-{day}.ppmd.7z').read_bytes()):
            raise ValueError(f'Changed archive {day}')
    tried=set(done)
    pending={}
    idle=time.time()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        while len(tried)<len(days) or pending:
            for day in days:
                if len(pending)>=workers+1:
                    break
                if day not in tried and (ARCH/f'prices-{day}.ppmd.7z').exists():
                    pending[day]=pool.submit(read_day,day)
                    tried.add(day)
            if not pending:
                if not follow or (finished and finished.exists()) or time.time()-idle>2400:
                    break
                time.sleep(10)
                continue
            day=next(iter(pending))
            future=pending.pop(day)
            try:
                stats=commit_day(db,groups,day,future.result())
                print(utc(),day,stats,flush=True)
            except Exception as exc:
                traceback.print_exc()
                with db:
                    db.execute('INSERT OR REPLACE INTO failures VALUES(?,?,?)',(day,utc(),str(exc)))
                if db.execute('SELECT count(*) FROM failures').fetchone()[0]>=10:
                    raise
            idle=time.time()
    count=db.execute('SELECT count(*) FROM checked').fetchone()[0]
    print('Committed dates',count,'of',len(days))
    db.close()
    if count!=len(days):
        raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=5)
    parser.add_argument('--follow',action='store_true')
    parser.add_argument('--finished',type=Path)
    args=parser.parse_args()
    import msvcrt
    DB.parent.mkdir(exist_ok=True)
    with (DB.parent/'writer.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        run(args.workers,args.follow,args.finished)
