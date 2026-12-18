"""Private aggregate research sample from public GDELT 2.1 English GKG batches."""
import datetime as dt
import hashlib
import io
import html
from headline_model import Classifier, REV
import json
import math
import re
import sqlite3
import time
import unicodedata
import urllib.parse as url
import urllib.request
import zipfile
from pathlib import Path

BASE='https://data.gdeltproject.org/gdeltv2/'
PATH=Path('data/alternative')
HOURS=tuple(range(0,24,2))
VERSION='gkg-v1'
UTC=dt.timezone.utc


def parse(blob):
    seen=set()
    found=[]
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if len(z.infolist())!=1 or z.infolist()[0].file_size>400_000_000:
            raise ValueError('Unexpected GKG archive')
        with z.open(z.infolist()[0]) as f:
            for line in f:
                fields=line.rstrip(b'\r\n').split(b'\t',16)
                if len(fields)<16 or fields[2]!=b'1':
                    continue
                loc=url.urlsplit(fields[4].decode('utf8','replace'))
                canonical=(loc.netloc.lower()+loc.path).rstrip('/')
                key=hashlib.sha256(canonical.encode()).hexdigest()
                if key in seen:
                    continue
                seen.add(key)
                slug=unicodedata.normalize('NFKD',url.unquote(loc.path)).encode('ascii','ignore').decode().lower()
                if 'pokemon' not in slug or not re.search(r'(^|[^a-z])(tcg|cards?|collectibles?|booster|packs?)([^a-z]|$)',slug):
                    continue
                if 'pocket' in slug:
                    continue
                tone=float(fields[15].split(b',')[0])
                if not math.isfinite(tone) or not -100<=tone<=100:
                    raise ValueError('GKG tone out of range')
                title=re.search(rb'<PAGE_TITLE>(.*?)</PAGE_TITLE>',line,re.I)
                found.append((key,tone,html.unescape(title[1].decode('utf8','replace')).strip() if title else None))
    if not seen:
        raise ValueError('No identifiable GKG documents')
    return len(seen),found


def collect(day):
    PATH.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(PATH/'daily.sqlite',timeout=60)
    db.executescript("""
       CREATE TABLE IF NOT EXISTS batches(stamp TEXT PRIMARY KEY, observed_utc TEXT, url TEXT,sha TEXT,
                                         scanned INTEGER, hits INTEGER, version TEXT);
       CREATE TABLE IF NOT EXISTS matches(day TEXT, document_sha TEXT, stamp TEXT, tone REAL,
                                         PRIMARY KEY(day,document_sha));
       CREATE TABLE IF NOT EXISTS failures(stamp TEXT,observed_utc TEXT,error TEXT);
       CREATE TABLE IF NOT EXISTS headline_scores(day TEXT,document_sha TEXT,revision TEXT,score REAL,
             computed_utc TEXT, PRIMARY KEY(day,document_sha,revision));
    """)
    model=None
    for hour in HOURS:
        stamp=f'{day:%Y%m%d}{hour:02d}0000'
        prior=db.execute('SELECT sha FROM batches WHERE stamp=?',(stamp,)).fetchone()
        if prior and not db.execute("""SELECT 1 FROM matches m WHERE stamp=? AND NOT EXISTS
              (SELECT 1 FROM headline_scores s WHERE m.day=s.day AND m.document_sha=s.document_sha AND revision=?)""",
              (stamp,REV)).fetchone():
            continue
        remote=BASE+stamp+'.gkg.csv.zip'
        try:
            with urllib.request.urlopen(urllib.request.Request(remote,headers={'User-Agent':'RarityLabsResearch/1.0'}),timeout=50) as r:
                raw=r.read(40_000_000)
            n,hits=parse(raw)
            observed=dt.datetime.now(UTC).isoformat()
            if prior and prior[0]!=hashlib.sha256(raw).hexdigest():
                raise ValueError('GKG batch changed since first observation')
            if hits and model is None:
                model=Classifier()
            with db:
                db.execute('INSERT OR IGNORE INTO batches VALUES(?,?,?,?,?,?,?)',
                           (stamp,observed,remote,hashlib.sha256(raw).hexdigest(),n,len(hits),VERSION))
                db.executemany('INSERT OR IGNORE INTO matches VALUES(?,?,?,?)',
                               [(day,key,stamp,tone) for key,tone,text in hits])
                for key,tone,text in hits:
                    score=model.score(text) if text else None
                    db.execute('INSERT OR IGNORE INTO headline_scores VALUES(?,?,?,?,?)',
                               (day,key,REV,score,dt.datetime.now(UTC).isoformat()))
            print(stamp,n,len(hits),flush=True)
        except Exception as exc:
            with db:
                db.execute('INSERT INTO failures VALUES(?,?,?)',(stamp,dt.datetime.now(UTC).isoformat(),str(exc)))
            print(stamp,str(exc),flush=True)
            if getattr(exc,'code',0) in (403,429):
                break
        time.sleep(2)
    n,total,available=db.execute('SELECT count(*),sum(scanned),max(observed_utc) FROM batches WHERE stamp LIKE ?',
                                 (f'{day:%Y%m%d}%',)).fetchone()
    count,tone=db.execute('SELECT count(*),avg(tone) FROM matches WHERE day=?',(day,)).fetchone()
    processed,scored,sent,asof=db.execute(
        'SELECT count(*),count(score),avg(score),max(computed_utc) FROM headline_scores WHERE day=? AND revision=?',
        (day,REV)).fetchone()
    ready=n==len(HOURS) and processed==count
    if asof:
        available=max(available,asof)
    row=dict(source='GDELT 2.1 English GKG',day=str(day),available_utc=available,version=VERSION,
             batches=n,expected=len(HOURS),batch_document_count=total,distinct_hits=count,
             mean_document_tone=tone if n==len(HOURS) else None,complete=ready,
             headline_model=REV,scored_titles=scored,mean_headline_score=sent if ready else None)
    print(row,flush=True)
    (PATH/f'{day}.json').write_text(json.dumps(row,indent=2)+'\n')
    db.close()
    return row['complete']


if __name__=='__main__':
    now=dt.datetime.now(UTC)
    day=now.date() if now.hour>=23 else now.date()-dt.timedelta(days=1)
    if not collect(day):
        raise SystemExit('Incomplete GDELT sample. Retry only missing batches.')
