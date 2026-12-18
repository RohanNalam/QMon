from pathlib import Path
import datetime as dt, json, sqlite3, hashlib, time, urllib.request, urllib.error
from email.utils import parsedate_to_datetime
from contextlib import contextmanager
import os
ROOT=Path('data/prospective')
UTC=dt.timezone.utc
def now():return dt.datetime.now(UTC)
def utc():return now().isoformat()
def hashbytes(x):return hashlib.sha256(x).hexdigest()
def write_once(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('Content conflict '+str(path))
        return
    tmp=path.with_suffix(path.suffix+'.'+str(os.getpid())+'.part')
    with tmp.open('wb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    if path.exists():raise FileExistsError(path)
    tmp.rename(path)
def put(path,doc):write_once(path,json.dumps(doc,sort_keys=True,allow_nan=False,indent=2).encode())
def connect():
    ROOT.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(ROOT/'ledger.sqlite',timeout=60)
    db.row_factory=sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(job TEXT, started TEXT, finished TEXT, status TEXT, detail TEXT, PRIMARY KEY(job,started));
    CREATE TABLE IF NOT EXISTS sources(provider TEXT PRIMARY KEY,next_check TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS builds(day TEXT PRIMARY KEY, stamp TEXT, observed TEXT, dataset TEXT UNIQUE, quotes INTEGER, variants INTEGER, source TEXT);
    CREATE TABLE IF NOT EXISTS observations(day TEXT,variant INTEGER,product INTEGER,printing TEXT,price REAL, PRIMARY KEY(day,product,printing),UNIQUE(day,variant)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS releases(run TEXT PRIMARY KEY,origin TEXT,generated TEXT,model TEXT,dataset TEXT,info TEXT,manifest TEXT,UNIQUE(origin,model,dataset,info));
    CREATE TABLE IF NOT EXISTS outcomes(run TEXT,h INTEGER,target TEXT,observed TEXT,metrics TEXT,PRIMARY KEY(run,h));
    CREATE TABLE IF NOT EXISTS signals(key TEXT PRIMARY KEY,provider TEXT,url TEXT,published TEXT,observed TEXT,available TEXT,record TEXT);
    CREATE TABLE IF NOT EXISTS batches(provider TEXT,batch TEXT,available TEXT,sha TEXT,n INTEGER,hits INTEGER,PRIMARY KEY(provider,batch));
    """)
    for table in ('releases','outcomes','builds','observations','signals','batches'):
        for cmd in ['UPDATE','DELETE']:
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS protect_{table}_{cmd} BEFORE {cmd} ON {table}
                              BEGIN SELECT RAISE(ABORT,'Immutable entry'); END""")
    return db
@contextmanager
def job(db,name):
    s=utc()
    with db:db.execute("INSERT INTO jobs VALUES(?,?,NULL,'running',NULL)",(name,s))
    log=[]
    try:
        yield log
    except Exception as exc:
        msg=type(exc).__name__+' '+str(exc)[:180].split('?')[0]
        with db:db.execute("UPDATE jobs SET finished=?,status='failed',detail=? WHERE job=? AND started=?",(utc(),msg,name,s))
        raise
    else:
        with db:db.execute("UPDATE jobs SET finished=?,status='ok',detail=? WHERE job=? AND started=?",(utc(),' '.join(log),name,s))
def fetch(db,provider,url,limit=40000000,headers=None):
    start=db.execute('SELECT next_check FROM sources WHERE provider=?',(provider,)).fetchone()
    if start and start[0]>utc(): raise RuntimeError('Provider cooldown until '+start[0])
    for i in range(4):
        time.sleep(.21 if i==0 else 2**i)
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'RarityLabsResearch/2.0',**(headers or {})})
            with urllib.request.urlopen(req,timeout=45) as r:
                if r.geturl().split('/')[2]!=url.split('/')[2]:raise ValueError('Unexpected provider redirect')
                raw=r.read(limit+1)
                if not raw or len(raw)>limit:raise ValueError('Unexpected response size')
                return raw
        except urllib.error.HTTPError as e:
            if e.code in (401,403,429):
                raw=e.headers.get('Retry-After','900')
                until=now()+dt.timedelta(seconds=max(610,int(raw))) if raw.isdigit() else parsedate_to_datetime(raw)
                with db:db.execute('INSERT OR REPLACE INTO sources VALUES(?,?,?)',(provider,until.astimezone(UTC).isoformat(),str(e.code)))
                raise
            if e.code<500 or i==3:raise
        except OSError:
            if i==3:raise
