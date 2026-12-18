"""Rarity Labs web server. Serves allowlisted assets and read-only research endpoints.

It listens on 127.0.0.1 only. On a public server a reverse proxy (deploy/Caddyfile) handles HTTPS and
forwards requests here; set RARITY_PUBLIC_HOSTS to the domain names it should answer for.
"""
from contextlib import closing
from functools import lru_cache
import csv
import datetime
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit, parse_qs
import pyarrow.parquet as pq
from live_view import Live, quote_freshness, quotes as live_quotes, status as live_status

ROOT=Path(__file__).resolve().parent
WEB=ROOT/'web'
FINAL=ROOT/'data/final'
SITE=ROOT/'site.local.json'
PICTURES=ROOT/'data/card_images.json'
SUBGROUPS=ROOT/'output/verification/subgroups.csv'
PICTURE_BASE='https://tcgplayer-cdn.tcgplayer.com/product/'
EMAIL=re.compile(r"[^@\s<>\"'?&#]+@[^@\s<>\"'?&#]+\.[A-Za-z]{2,}")
DB=(ROOT/'data/history.sqlite').as_uri()+'?mode=ro'
PORT=int(os.environ.get('RARITY_PORT','8765'))
# Host names the server answers to: this computer, plus any public domain names (comma-separated).
HOSTS={f'127.0.0.1:{PORT}',f'localhost:{PORT}'}|{h.strip().lower() for h in os.environ.get('RARITY_PUBLIC_HOSTS','').split(',') if h.strip()}
SOURCE='TCGCSV historical archive'
FILES={'/':(WEB/'index.html','text/html'),'/app.js':(WEB/'app.js','text/javascript'),
       '/styles.css':(WEB/'styles.css','text/css'),'/chart.js':(WEB/'chart.js','text/javascript'),
       '/echarts.js':(WEB/'node_modules/echarts/dist/echarts.min.js','text/javascript')}
# The paper and the full research report are shared by email, so the site does not serve them.


def read(p):
    return json.loads(p.read_bytes())


def rows(path):
    with path.open(encoding='utf8') as f:
        return list(csv.DictReader(f))


def group_coverage(path=SUBGROUPS):
    """Held-out RHM interval coverage by rarity, price band and quote activity, if the verification output exists."""
    if not path.exists():
        return []
    return [dict(h=int(r['h']),factor=r['factor'],group=r['group'],cases=int(r['cases']),coverage=float(r['coverage']))
            for r in rows(path) if r['period']=='test' and r['model']=='RHM' and r['coverage']
            and r['factor'] in ('rarity','price','activity')]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(s):
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in s.casefold()).split())


class Archive:
    def __init__(self):
        release=read(FINAL/'completed.json')
        self.version=release['lock']
        self.dataset=read(ROOT/'study.lock.json')['design']['dataset']
        if (self.version!=digest(ROOT/'confirmatory.lock.json') or release['scores']!=digest(FINAL/'results.csv')
                or self.version!=read(FINAL/'verification.json')['lock']):
            raise ValueError("Saved evaluation record mismatch")
        self.notices=read(ROOT/'events.json')+read(ROOT/'events_final.json')
        self.indices=rows(FINAL/'market_indices.csv')
        self.end=self.indices[-1]['day']
        self.dates=[row['day'] for row in self.indices]
        self.products={}
        self.choices={}
        self.tokens={}
        with closing(sqlite3.connect(DB,uri=True)) as db:
            fields={pid:(name,num,exp,date[:10]) for pid,name,num,exp,date in db.execute(
                'SELECT product_id,c.name,c.number,s.name,s.release_date FROM cards c JOIN sets s USING(group_id)')}
        for r in rows(FINAL/'variants.csv'):
            vid=int(r['variant'])
            pid=int(r['product_id'])
            name,number,exp,release=fields[pid]
            self.choices.setdefault(pid,[]).append(vid)
            self.products[vid]=dict(id=vid,product=pid,name=name,number=number,edition=exp,release=release,
                                    printing=r['printing'],key=r['name_key'],group=int(r['group_id']),rarity=r['rarity'])
            self.tokens[vid]=norm(f"{name} {number} {exp} {r['printing']} {pid}")
        self.default=self.choices[285378][0]
        pictured=card_pictures()
        for p in self.products.values():
            p['image']=picture_url(p['product']) if p['product'] in pictured else None
        self.snapshots=[]
        for h in [1,3,7,14,30]:
            meta=read(FINAL/f'test_{h}d.json')
            if meta['lock']!=self.version or meta['as_of']!=self.end:
                raise ValueError("Inconsistent projection window")
            t=pq.read_table(FINAL/f'latest_{h}d.parquet')
            self.snapshots.append((h,meta,t,{v:i for i,v in enumerate(t['variant'].to_pylist())}))
        self.models=[c for c in self.snapshots[0][2].column_names if c not in ('variant','price','lower80','upper80')]
        dev=ROOT/'data/research/experiments'
        self.report=dict(test=rows(FINAL/'results.csv'),validation=rows(dev/'validation.csv'),
                         paired=rows(FINAL/'paired_7d.csv'),coverage=rows(FINAL/'calibration.csv'),
                         simulation=rows(FINAL/'simulation.csv'),groups=group_coverage(),models=self.models,lock=self.version,
                         dataset=self.dataset,anchor=self.end,default=self.default)

    def search(self,q):
        keys=norm(q[:100]).split()
        if not keys:
            return []
        match=(v for v,s in self.tokens.items() if all(k in s for k in keys))
        order=sorted(match,key=lambda v:(not self.tokens[v].startswith(' '.join(keys)),len(self.tokens[v]),v))
        return [self.products[v] for v in order[:40]]

    def forecasts(self,v):
        points=[]
        for h,meta,t,lookup in self.snapshots:
            if v not in lookup:
                continue
            j=lookup[v]
            price=t['price'][j].as_py()
            values={k:price*math.exp(t[k][j].as_py()) for k in self.models+['lower80','upper80']}
            points.append(dict(h=h,day=meta['target'],generated=meta['latest_forecast_generated'],
                               base=price,values=values))
        return points

    @lru_cache(maxsize=128)
    def card(self,v):
        p=self.products[v]
        with closing(sqlite3.connect(DB,uri=True)) as db:
            raw=db.execute("""SELECT a.day,p.market FROM archives a LEFT JOIN prices p
                 ON p.day=a.day AND p.product_id=? AND p.printing=? AND p.source=?
                 WHERE a.day>=? ORDER BY a.day""",(p['product'],p['printing'],SOURCE,p['release'])).fetchall()
        prices={d:x if x and x>0 else None for d,x in raw}
        history=[[r['day'],prices[r['day']],float(r['geometric'])] for r in self.indices if r['day'] in prices]
        forecasts=self.forecasts(v)
        if forecasts and any(prices.get(self.end)!=f['base'] for f in forecasts):
            raise ValueError('Mismatched forecast anchor')
        events=[]
        for e in self.notices:
            related=p['group']==e['group_id'] or p['key'] in [s.casefold() for s in e['entities']]
            for typ,k in [('Notice','published'),('Release','scheduled_release')]:
                d=e[k]
                if typ=='Notice' and d==e['scheduled_release']:
                    continue
                if d in prices:
                    events.append(dict(type=typ,day=d,title=e['expansion'],url=e['url'],related=related))
        return dict(card=p,finishes=[self.products[x] for x in self.choices[p['product']]],
                    source=SOURCE,currency='USD',anchor=self.end,version=self.version,dataset=self.dataset,
                    history=history,forecasts=forecasts,events=sorted(events,key=lambda e:e['day']),
                    freshness=quote_freshness(history))

    def basket(self,ids):
        out=[]
        with closing(sqlite3.connect(DB,uri=True)) as db:
            for v in dict.fromkeys(ids):
                p=self.products[v]
                def value(d):
                    row=db.execute('SELECT market FROM prices WHERE day=? AND product_id=? AND printing=? AND source=?',
                                   (d,p['product'],p['printing'],SOURCE)).fetchone()
                    return row[0] if row and row[0] and row[0]>0 and d>=p['release'] else None
                now=value(self.end)
                forecast=self.forecasts(v)
                if any(f['base']!=now for f in forecast):
                    raise ValueError('Mismatched latest price')
                out.append(dict(card=p,price=now,previous=value(self.dates[-8]),forecasts=forecast))
        return out


def card_pictures(path=None):
    """Product IDs with a TCGplayer picture, from card_images.py. No file means no pictures."""
    try:
        return set(int(x) for x in json.loads((path or PICTURES).read_text(encoding='utf8'))['with_image'])
    except (OSError,ValueError,KeyError,TypeError):
        return set()


def picture_url(product,size='200w'):
    # Pictures load in the visitor's browser straight from TCGplayer; nothing is copied here.
    return f'{PICTURE_BASE}{int(product)}_{size}.jpg'


class Handler(BaseHTTPRequestHandler):
    def send_body(self,status,kind,body):
        self.send_response(status)
        self.send_header('Content-Type',kind+('; charset=utf-8' if kind!='application/pdf' else ''))
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store' if kind=='application/json' else 'no-cache')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tcgplayer-cdn.tcgplayer.com")
        self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self,format,*args):
        # Visitors' searches and the card IDs in their collections travel in request URLs.
        # Nothing about a visitor's requests is written anywhere.
        pass

    def live_card(self,v):
        # The prospective ledger is optional. A failure there must never hide the archive.
        try:
            return self.server.live.card(v)
        except Exception as exc:
            return dict(available=False,reason='Prospective ledger unavailable ('+type(exc).__name__+').')

    def with_quotes(self,v):
        # Daily quotes collected after the archive extend the history; the archive itself is untouched.
        s=self.server.archive
        base=s.card(v)
        try:
            extra=live_quotes(v,s.end)
        except Exception:
            extra=[]
        if not any(p is not None for _,p in extra):
            return dict(base,quotes_through=s.end)
        history=base['history']+[[d,p,None] for d,p in extra]
        return dict(base,history=history,freshness=quote_freshness(history),quotes_through=extra[-1][0])

    def latest_quote(self,v):
        history=self.with_quotes(v)['history']
        seen=[(d,p) for d,p,_ in history if p is not None and d>self.server.archive.end]
        if not seen:
            return None
        day,price=seen[-1]
        back=str(datetime.date.fromisoformat(day)-datetime.timedelta(days=7))
        return dict(day=day,price=price,previous=dict((d,p) for d,p,_ in history).get(back))

    def live_status(self):
        try:
            return live_status(archive_end=self.server.archive.end)
        except Exception as exc:
            return dict(error='Prospective ledger unavailable ('+type(exc).__name__+').',archive_end=self.server.archive.end)

    def site_settings(self):
        # Owner details such as the contact address live in site.local.json, which git ignores,
        # so they never end up in the code repository. Format: site.example.json.
        try:
            raw=json.loads(SITE.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):
            return {}
        if not isinstance(raw,dict):
            return {}
        out={}
        email=str(raw.get('contact_email','')).strip()
        if EMAIL.fullmatch(email):
            out['contact_email']=email
        link=str(raw.get('abstract_url','')).strip()
        parts=urlsplit(link)
        if len(link)<=500 and parts.scheme=='https' and parts.netloc and not re.search(r'[\s"<>\\]',link):
            out['abstract_url']=link
        return out

    def do_GET(self):
        if (self.headers.get('Host') or '').lower() not in HOSTS:
            return self.send_error(400)
        url=urlsplit(self.path)
        q=parse_qs(url.query,max_num_fields=1000) if len(url.query)<4096 and url.query.count('&')<8 else {}
        s=self.server.archive
        try:
            if url.path in FILES:
                path,kind=FILES[url.path]
                return self.send_body(200,kind,path.read_bytes())
            if url.path=='/api/research':
                result=s.report
            elif url.path=='/api/status':
                result=self.live_status()
            elif url.path=='/api/site':
                result=self.site_settings()
            elif url.path=='/api/search':
                result=s.search(q.get('q',[''])[0])
            elif url.path=='/api/card':
                v=int(q.get('id',[s.default])[0])
                result=dict(self.with_quotes(v),live=self.live_card(v))
            elif url.path=='/api/basket':
                ids=[int(x) for x in q.get('ids',[''])[0].split(',') if x]
                if len(ids)>100:
                    raise ValueError
                result=[dict(item,quote=self.latest_quote(item['card']['id'])) for item in s.basket(ids)]
            else:
                return self.send_error(404)
            self.send_body(200,'application/json',json.dumps(result,allow_nan=False).encode())
        except (KeyError,ValueError):
            self.send_error(400,'Invalid or unavailable selection')
        except (OSError,sqlite3.Error):
            self.send_error(503,'Archive unavailable')


if __name__=='__main__':
    archive=Archive()
    with ThreadingHTTPServer(('127.0.0.1',PORT),Handler) as server:
        server.archive=archive
        server.live=Live()
        print(f'Rarity Labs local preview at http://127.0.0.1:{PORT}/',flush=True)
        server.serve_forever()
