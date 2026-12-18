"""Read-only view of the prospective (v2) forecast ledger for the local explorer.

Never writes to the ledger or to any run folder. Each response says which run it comes
from, when it was generated, how many of its horizons have matured and been scored, and
what the development period showed for this architecture against simpler ones.
"""
from contextlib import closing
import csv, datetime as dt, hashlib, json, os, sqlite3, threading
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent
LEDGER = ROOT/'data/prospective/ledger.sqlite'
RUNS = ROOT/'data/prospective/runs'
DEV = ROOT/'data/prospective/development/summary.csv'
COLUMNS = ['variant', 'price', 'point', 'q10', 'q50', 'q90', 'prob_up', 'top_feature']
STALE_AFTER_DAYS = 2


def today():
    """UTC date. RARITY_TODAY=YYYY-MM-DD previews a later date (display only, nothing is written)."""
    preview = os.environ.get('RARITY_TODAY')
    return dt.date.fromisoformat(preview) if preview else dt.datetime.now(dt.timezone.utc).date()


def _ledger():
    return sqlite3.connect(LEDGER.as_uri()+'?mode=ro', uri=True)


def development_evidence():
    """Development (Jan–Jun 2026) skill against persistence for the published architecture
    ('v2', residual correction) and for direct learning with identical inputs."""
    if not DEV.exists():
        return {}
    out = {}
    with DEV.open(encoding='utf8') as f:
        for r in csv.DictReader(f):
            if r['model'] in ('v2', 'full_direct', 'price', 'RHM'):
                out.setdefault(int(r['h']), {})[r['model']] = dict(skill=float(r['skill']), log_mae=float(r['log_mae']),
                                                                  cases=int(r['cases']))
    return out


class Live:
    """Caches the latest v2 run; reloads when the ledger records a newer one."""

    def __init__(self):
        self.lock = threading.Lock()
        self.run = None
        self.evidence = development_evidence()

    def _latest(self):
        if not LEDGER.exists():
            return None
        with closing(_ledger()) as db:
            row = db.execute("""SELECT run,origin,generated,model,manifest FROM releases
                                WHERE model LIKE 'RHM-v2%' ORDER BY generated DESC LIMIT 1""").fetchone()
            if not row:
                return None
            scored = db.execute('SELECT count(*) FROM outcomes WHERE run=?', (row[0],)).fetchone()[0]
            persistence = db.execute("""SELECT run FROM releases WHERE model LIKE 'Persistence%' AND origin=?
                                        ORDER BY generated DESC LIMIT 1""", (row[1],)).fetchone()
        return dict(run=row[0], origin=row[1], generated=row[2], model=row[3], manifest_sha=row[4],
                    scored=scored, persistence=persistence[0] if persistence else None)

    def _load(self, info):
        folder = RUNS/info['run']
        raw = (folder/'manifest.json').read_bytes()
        if hashlib.sha256(raw).hexdigest() != info['manifest_sha']:
            raise ValueError('Run manifest does not match the ledger')
        manifest = json.loads(raw)
        frames = {}
        for entry in manifest['frames']:
            path = folder/f"{entry['h']}.parquet"
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha']:
                raise ValueError('Forecast file does not match its manifest')
            names = pq.read_schema(path).names  # explanations exist only at 1, 3, 7, 14 and 30 days
            t = pq.read_table(path, columns=[c for c in COLUMNS if c in names]).to_pydict()
            frames[entry['h']] = (entry['target'], t, {v: i for i, v in enumerate(t['variant'])})
        sims = None
        if (folder/'simulations.parquet').exists():
            s = pq.read_table(folder/'simulations.parquet').to_pydict()
            sims = (s, {v: i for i, v in enumerate(s['variant'])})
        return dict(info=info, frames=frames, sims=sims, extra=manifest.get('extra', {}))

    def current(self):
        info = self._latest()
        if info is None:
            return None
        with self.lock:
            if self.run is None or self.run['info']['run'] != info['run']:
                self.run = self._load(info)
            else:
                self.run['info'] = info   # scored count can change without a new run
            return self.run

    def card(self, variant, on=None):
        run = self.current()
        if run is None:
            return dict(available=False, reason='No prospective forecast has been published.')
        info = run['info']
        on = on or today()
        age = (on - dt.date.fromisoformat(info['origin'])).days
        rows = []
        for h in sorted(run['frames']):
            target, t, lookup = run['frames'][h]
            j = lookup.get(variant)
            if j is None:
                continue
            rows.append(dict(h=h, day=target, passed=target < str(on), base=t['price'][j], point=t['point'][j], q10=t['q10'][j],
                             q50=t['q50'][j], q90=t['q90'][j], prob_up=t['prob_up'][j],
                             driver=t['top_feature'][j] if 'top_feature' in t else None))
        paths = []
        if run['sims'] and variant in run['sims'][1]:
            s, lookup = run['sims']
            i = lookup[variant]
            paths = [s[k][i] for k in s if k.startswith('path')]
        base = dict(available=bool(rows), run=info['run'], model=info['model'], origin=info['origin'],
                    generated=info['generated'], age_days=age, stale=age > STALE_AFTER_DAYS,
                    expired=max(run['frames'][h][0] for h in run['frames']) < str(on),
                    scored_horizons=info['scored'], horizons_published=len(run['frames']),
                    persistence_run=info['persistence'], status=run['extra'].get('status', 'experimental'),
                    development=self.evidence)
        if not rows:
            base['reason'] = 'This printing lacked the 31 consecutive quotes needed at the forecast origin.'
        return dict(base, forecasts=rows, paths=paths)


def quotes(variant, after):
    """Daily quotes collected after the archive: one [day, price] per calendar day from the day after
    `after` through the latest build. None where the printing had no quote or the day has no build."""
    if not LEDGER.exists():
        return []
    with closing(_ledger()) as db:
        got = dict(db.execute("""SELECT b.day,o.price FROM builds b LEFT JOIN observations o
                                 ON o.day=b.day AND o.variant=? WHERE b.day>? ORDER BY b.day""", (variant, after)))
    if not got:
        return []
    out, d, last = [], dt.date.fromisoformat(after) + dt.timedelta(days=1), max(got)
    while str(d) <= last:
        out.append([str(d), got.get(str(d))])
        d += dt.timedelta(days=1)
    return out


def status(on=None, archive_end='2026-12-16'):
    """Plain facts about how current the live side is, for the Guide page.

    prospective.market downloads only the current TCGCSV build, which is replaced after about a day.
    daily.py recovers a missed day from TCGCSV's dated archive. A day missing from that archive too is
    lost: it cannot be scored, and because forecasts need 31 consecutive daily quotes (financial.py
    eligibility), no new forecast is possible until 31 days after it.
    """
    on = on or today()
    out = dict(today=str(on), archive_end=archive_end, builds=0, last_build=None, build_age_days=None,
               missing_days=[], next_forecast_day=None, run=None)
    if not LEDGER.exists():
        return out
    with closing(_ledger()) as db:
        have = {d for (d,) in db.execute('SELECT day FROM builds')}
        run = db.execute("""SELECT run,origin,generated,model FROM releases WHERE model LIKE 'RHM-v2%'
                            ORDER BY generated DESC LIMIT 1""").fetchone()
        scored = db.execute('SELECT count(*) FROM outcomes WHERE run=?', (run[0],)).fetchone()[0] if run else 0
        fill = db.execute("SELECT detail FROM jobs WHERE job='fill' AND status='ok' ORDER BY started DESC LIMIT 1").fetchone()
        recovered = db.execute("SELECT count(*) FROM builds WHERE source LIKE '%/archive/%'").fetchone()[0]
    first = dt.date.fromisoformat(archive_end) + dt.timedelta(days=1)
    gone = on - dt.timedelta(days=2)    # the newest day that can no longer be downloaded
    missing = [str(first + dt.timedelta(days=k)) for k in range(max(0, (gone - first).days + 1))
               if str(first + dt.timedelta(days=k)) not in have]
    last = max(have) if have else None
    # A day TCGCSV no longer has in its dated archive is lost for good; any other gap is filled by daily.py.
    reported = set((fill[0] or '').replace('lost ', ' lost:').split()) if fill else set()
    lost = [d for d in missing if 'lost:'+d in reported]
    out.update(builds=len(have), last_build=last, missing_days=missing, lost_days=lost, recovered_days=recovered,
               build_age_days=(on - dt.date.fromisoformat(last)).days if last else None,
               next_forecast_day=str(dt.date.fromisoformat(lost[-1]) + dt.timedelta(days=31)) if lost else None)
    if run:
        manifest = json.loads((RUNS/run[0]/'manifest.json').read_bytes())
        targets = sorted(f['target'] for f in manifest['frames'])
        out['run'] = dict(run=run[0], origin=run[1], generated=run[2], model=run[3], first_target=targets[0],
                          last_target=targets[-1], horizons=len(targets), scored=scored,
                          passed=sum(t < str(on) for t in targets),
                          unscorable=sum(t in lost for t in targets), waiting=sum(t in missing and t not in lost for t in targets),
                          age_days=(on - dt.date.fromisoformat(run[1])).days, expired=targets[-1] < str(on))
    return out


def quote_freshness(history, window=30):
    """How long the latest quote has been unchanged and how often it moved recently.
    history: [[day, price or None, index], ...] in date order."""
    seen = [(d, p) for d, p, _ in history if p is not None]
    if not seen:
        return dict(unchanged_days=None, changes=None, window=0)
    last_day, last = seen[-1]
    # Calendar days since the first observation of the current value. None: it never changed.
    first, changed = last_day, False
    for d, p in reversed(seen[:-1]):
        if p != last:
            changed = True
            break
        first = d
    unchanged = (dt.date.fromisoformat(last_day) - dt.date.fromisoformat(first)).days if changed else None
    recent = [p for _, p in seen[-(window+1):]]
    changes = sum(1 for a, b in zip(recent, recent[1:]) if a != b)
    return dict(unchanged_days=unchanged, changes=changes, window=len(recent)-1, last_day=last_day)
