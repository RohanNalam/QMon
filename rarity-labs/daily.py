"""Daily update for the live side of Rarity Labs. Run once a day; it can be started from any folder:

    .venv\\Scripts\\python.exe daily.py

Steps, each written to data/prospective/daily.log and to the ledger's jobs table:
  1. market    download the current TCGCSV build (prospective.market, unchanged)
  2. fill      recover any day the update missed from TCGCSV's dated archive, the same source
               the study history was built from
  3. forecast  refit when the month changes, then publish a v2 forecast (prospective.forward, unchanged)
  4. score     publish the no-change baseline and score forecasts whose date has arrived
               (prospective.publication, unchanged)

A recovered day keeps TCGCSV's own timestamp, records when it was actually downloaded and names the
archive file as its source, so it stays distinguishable from a day collected live. Only prices are
recovered. Forecasts are never made after the fact. Exit code 1 means a step failed; the next run retries.
After each run alerts.py pings the heartbeat check, and on a failure sends the alerts set up in
alerts.local.json. It runs on Windows (scheduled task) and Linux (systemd timer, see deploy/).
"""
import os, sys
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
if sys.stdout is None:
    # Started by pythonw.exe (the scheduled task), which has no console: keep all output in a file.
    Path('data/prospective').mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open('data/prospective/daily-output.log', 'a', encoding='utf8', buffering=1)

import csv, datetime as dt, sys, tempfile, traceback, urllib.error, urllib.request
from contextlib import closing
from email.utils import parsedate_to_datetime
import py7zr
from prospective.core import ROOT, connect, fetch, hashbytes, job, put, utc, write_once
from ingest import items, money
import alerts

SITE = 'https://tcgcsv.com'
FIRST = dt.date(2026, 12, 17)    # first day after the study archive
MIN_QUOTES = 12000               # the coverage floor prospective.market uses
UA = 'RarityLabsResearch/2.0'


def say(*parts):
    line = utc()[:19]+'Z '+' '.join(str(p) for p in parts)
    print(line, flush=True)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT/'daily.log').open('a', encoding='utf8') as f:
        f.write(line+'\n')


def variant_index():
    with Path('data/final/variants.csv').open(encoding='utf8') as f:
        return {(int(r['product_id']), r['printing']): (int(r['variant']), int(r['group_id'])) for r in csv.DictReader(f)}


def gaps(have, current):
    """Days after the study archive and before the current build that have no build."""
    d, out = FIRST, []
    while d < current:
        if str(d) not in have:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def parse(day, path, index):
    """Matched quotes from one dated archive, with the checks the daily download applies."""
    with tempfile.TemporaryDirectory() as tmp, py7zr.SevenZipFile(path) as z:
        names = sorted(n for n in z.getnames() if n.startswith(f'{day}/3/') and n.endswith('/prices'))
        if not names:
            raise ValueError('No Pokémon prices in archive')
        z.extract(path=tmp, targets=names)
        rows, seen, total, files = [], set(), 0, {}
        for n in names:
            gid = int(n.split('/')[2])
            data = (Path(tmp)/n).read_bytes()
            files[n] = hashbytes(data)
            for r in items(data):
                total += 1
                k = r['productId'], r.get('subTypeName') or 'Unknown'
                if k in seen:
                    raise ValueError('Duplicate price')
                seen.add(k)
                if k not in index or index[k][1] != gid:
                    continue
                price = money(r.get('marketPrice'))
                if price:
                    rows.append((str(day), index[k][0], *k, price))
    return rows, total, files


def last_modified(url):
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return parsedate_to_datetime(r.headers['Last-Modified']).astimezone(dt.timezone.utc)


def fill(db, day, index):
    """Recover one missed day. Returns the number of quotes saved, or None if TCGCSV has no archive."""
    url = f'{SITE}/archive/tcgplayer/prices-{day}.ppmd.7z'
    try:
        modified = last_modified(url)
        raw = fetch(db, 'tcgcsv', url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    # Keep the stamp inside its own day so prospective.market's "newer build" test is unaffected
    # if TCGCSV ever re-uploads an old archive. The real Last-Modified stays in the manifest.
    stamp = min(modified.strftime('%Y-%m-%dT%H:%M:%S+0000'), f'{day}T23:59:59+0000')
    folder = ROOT/'raw'/str(day)
    write_once(folder/'archive.ppmd.7z', raw)
    rows, total, files = parse(day, folder/'archive.ppmd.7z', index)
    if len(rows) < MIN_QUOTES:
        raise ValueError(f'Implausible coverage: {len(rows)} quotes')
    put(folder/'archive-manifest.json', dict(stamp=stamp, source=url, last_modified=modified.isoformat(),
                                            archive_sha256=hashbytes(raw), files=files, category=3, recovered=True))
    dataset = hashbytes((folder/'archive-manifest.json').read_bytes())
    with db:
        db.execute('INSERT INTO builds VALUES(?,?,?,?,?,?,?)', (str(day), stamp, utc(), dataset, total, len(rows), url))
        db.executemany('INSERT INTO observations VALUES(?,?,?,?,?)', rows)
    return len(rows)


def step(name, failed, fn):
    try:
        result = fn()
        say(name+':', result if result is not None else 'ok')
        return result
    except Exception as exc:
        failed.append(name)
        say(name+' failed:', type(exc).__name__, str(exc)[:300])
        with (ROOT/'daily.log').open('a', encoding='utf8') as f:
            traceback.print_exc(file=f)


def update():
    from prospective import forward, market, publication
    failed = []
    with closing(connect()) as db:
        say('Update started')
        def current_day():
            stamp = fetch(db, 'tcgcsv', SITE+'/last-updated.txt', 256).decode().strip()
            return dt.datetime.fromisoformat(stamp).astimezone(dt.timezone.utc).date()
        current = step("build", failed, current_day)

        def download():
            have = {d for (d,) in db.execute('SELECT day FROM builds')}
            if str(current) in have:
                return f"already have {current}"
            market.sync(db)
            return f"saved {current}" if db.execute("SELECT 1 FROM builds WHERE day=?", (str(current),)).fetchone() else "no newer build"
        if current:
            step('market', failed, download)

            def recover():
                have = {d for (d,) in db.execute('SELECT day FROM builds')}
                missed = gaps(have, current)
                if not missed:
                    return 'no missed days'
                index = variant_index()
                with job(db, 'fill') as log:
                    for d in missed:
                        n = fill(db, d, index)
                        log.append(f'recovered {d} {n}' if n is not None else f'lost {d}')
                return ' · '.join(log)
            step('fill', failed, recover)

        def forecast():
            version = forward.train(db)
            forward.forecast(db, version)
            return version
        step('forecast', failed, forecast)

        def score():
            with job(db, 'persistence'):
                publication.baseline(db)
            publication.evaluate(db)
            return db.execute("SELECT detail FROM jobs WHERE job='maturity' ORDER BY started DESC LIMIT 1").fetchone()[0]
        step('score', failed, score)
    say('Update finished'+(' with failures: '+', '.join(failed) if failed else ''))
    return failed


def take_lock(handle):
    """Exclusive, non-blocking lock on Windows and Linux. False if another update holds it."""
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT/'daily.lock').open('a+b') as lock:
        if not take_lock(lock):
            say('Another update is already running. Nothing done.')
            return 1
        try:
            failed = update()
        except Exception as exc:
            failed = ['update']
            say('Update stopped:', type(exc).__name__, str(exc)[:300])
            with (ROOT/'daily.log').open('a', encoding='utf8') as f:
                traceback.print_exc(file=f)
        sent = alerts.report(not failed, utc()[:10], failed, log=lambda m: say(m))
        if sent:
            say('Alerts sent:', ', '.join(sent))
        return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
