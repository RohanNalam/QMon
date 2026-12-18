"""Single paced downloader. Files appear only after a complete response."""
import datetime as dt
import hashlib
import http.client
import json
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from ingest import START, day_range, items, UA

END = dt.date(2026, 12, 16)
CACHE = Path('cache')
CAT = CACHE / 'catalog'
ARCH = CACHE / 'archives'

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def digest(b):
    return hashlib.sha256(b).hexdigest()

def log(**values):
    with (CACHE/'downloads.jsonl').open('a', encoding='utf8') as f:
        print(json.dumps(dict(time=utc(), **values)), file=f)

class Client:
    def __init__(self):
        self.conn = http.client.HTTPSConnection('tcgcsv.com',timeout=60)
        pace=CACHE/'archive-delay'
        self.delay=float(pace.read_text()) if pace.exists() else 1.35

    def get(self, url, path=None):
        if path and path.exists():
            b = path.read_bytes()
            check = path.with_suffix(path.suffix+'.sha256')
            if check.exists() and digest(b) != check.read_text().strip():
                raise ValueError(f'Cached checksum mismatch {path}')
            return b
        for attempt in range(5):
            time.sleep(self.delay if url.endswith('.7z') else .4)
            try:
                self.conn.request('GET',url,headers={'User-Agent':UA})
                r = self.conn.getresponse()
                b = r.read()
                if r.status != 200:
                    log(url=url, status=r.status, attempt=attempt+1)
                    if r.status == 404:
                        raise LookupError(url)
                    if r.status in (401,403):
                        raise RuntimeError(f'Access denied: {url}')
                    if r.status == 429:
                        delay=r.getheader('Retry-After','600')
                        try:
                            seconds=max(610,int(delay) if delay.isdigit() else parsedate_to_datetime(delay).timestamp()-time.time()+5)
                        except (TypeError,ValueError,OverflowError):
                            seconds=610
                        self.delay=min(30,self.delay*2)
                        (CACHE/'archive-delay').write_text(str(self.delay))
                        (CACHE/'cooldown').write_text(str(time.time()+seconds))
                        print(utc(),'Throttled, waiting',seconds,'seconds. New interval',self.delay,flush=True)
                        time.sleep(seconds)
                    raise OSError(r.status)
                if url.endswith('.7z'):
                    if not b.startswith(b'7z\xbc\xaf\x27\x1c'):
                        raise ValueError('Bad archive signature')
                    etag = r.getheader('ETag','').strip('"')
                    if len(etag)==32 and etag != hashlib.md5(b).hexdigest():
                        raise ValueError('Archive ETag mismatch')
                elif path:
                    items(b)
                sha = digest(b)
                if path:
                    path.parent.mkdir(exist_ok=True,parents=True)
                    tmp = path.with_suffix(path.suffix+'.partial')
                    tmp.write_bytes(b)
                    path.with_suffix(path.suffix+'.sha256').write_text(sha)
                    tmp.replace(path)
                log(url=url,status=200,sha256=sha,size=len(b),attempt=attempt+1)
                return b
            except (OSError,http.client.HTTPException,ValueError) as exc:
                self.conn.close()
                log(url=url,error=str(exc),attempt=attempt+1)
                if attempt==4:
                    raise
                time.sleep(2**attempt)

def download():
    CACHE.mkdir(exist_ok=True)
    cooldown=CACHE/'cooldown'
    if cooldown.exists():
        time.sleep(max(0,float(cooldown.read_text())-time.time()))
    client = Client()
    marker = CACHE/'catalog-build.txt'
    if not marker.exists():
        stamp = client.get('/last-updated.txt').decode().strip()
        dt.datetime.strptime(stamp,'%Y-%m-%dT%H:%M:%S%z')
        folder = CAT/stamp[:10]
        groups = items(client.get('/tcgplayer/3/groups',folder/'groups.json'))
        if not groups:
            raise ValueError('Missing catalog')
        for n,g in enumerate(groups,1):
            gid=int(g['groupId'])
            client.get(f'/tcgplayer/3/{gid}/products',folder/f'{gid}.json')
            if n%25==0:
                print(utc(),'groups',n,flush=True)
        if client.get('/last-updated.txt').decode().strip()!=stamp:
            raise RuntimeError('Build changed, rerun')
        marker.write_text(stamp)
        print('Catalog pinned',stamp,len(groups),flush=True)
    failures=[]
    for day in day_range(START,END):
        name = f'prices-{day}.ppmd.7z'
        try:
            client.get('/archive/tcgplayer/'+name,ARCH/name)
            print(utc(),day,flush=True)
        except (LookupError,OSError,http.client.HTTPException,ValueError) as exc:
            failures.append(day)
            print('Failed',day,exc,flush=True)
    if failures:
        raise SystemExit(f'Failed dates: {failures}')

if __name__=='__main__':
    import msvcrt
    CACHE.mkdir(exist_ok=True)
    with (CACHE/'download.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        download()
