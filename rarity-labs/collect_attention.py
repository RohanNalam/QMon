"""Species-level attention from Wikimedia page views (English Wikipedia, human users only).

Why this source: the counts are recorded per calendar day when the views happen, so a backfill
reports what was observable then, not today's cumulative engagement. It measures attention,
not sentiment, and only at species level: it cannot separate printings, finishes or sets.

Availability rule used by any feature built from this table:
  * prospective rows: usable from their first_observed_utc;
  * backfilled rows (first observed long after the day): usable for origin t only when
    day <= t - LAG_DAYS, a conservative stand-in for Wikimedia's roughly daily publication.
Backfilled rows are flagged and must be reported separately from prospective ones.

Data: Wikimedia Analytics Query Service, pageviews per article (CC0). Respect the User-Agent
policy: set RARITY_CONTACT to a contact URL or address before large runs.

Usage (from rarity-labs):
  python collect_attention.py backfill 2024-01-01   # one request per article, whole range
  python collect_attention.py daily                 # yesterday and the day before, all articles
  python collect_attention.py articles              # list the article titles that would be queried
"""
import datetime as dt, hashlib, json, math, os, sqlite3, sys, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT/'data/alternative/attention.sqlite'
CANDIDATES = ROOT/'data/prospective/entities/candidates.json'
API = ('https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia.org/'
       'all-access/user/{title}/daily/{start}00/{end}00')
LAG_DAYS = 2
UTC = dt.timezone.utc
VERSION = 'wikimedia-pageviews-v1'


def now():
    return dt.datetime.now(UTC).isoformat()


def agent():
    contact = os.environ.get('RARITY_CONTACT', '').strip()
    return 'RarityLabsResearch/2.0 (academic collectibles study' + (f'; {contact}' if contact else '') + ')'


def connect(path=None):
    path = path or DB  # read at call time so tests can redirect it
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS articles(title TEXT PRIMARY KEY, dex TEXT, products INTEGER, added_utc TEXT);
      CREATE TABLE IF NOT EXISTS requests(title TEXT, start TEXT, end TEXT, fetched_utc TEXT, status INTEGER,
                                          sha TEXT, rows INTEGER, PRIMARY KEY(title,start,end,fetched_utc));
      CREATE TABLE IF NOT EXISTS views(title TEXT, day TEXT, views INTEGER, first_observed_utc TEXT,
                                       backfilled INTEGER, version TEXT, PRIMARY KEY(title,day)) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS revisions(title TEXT, day TEXT, views INTEGER, observed_utc TEXT);
      CREATE TRIGGER IF NOT EXISTS keep_first_views BEFORE UPDATE ON views
        BEGIN SELECT RAISE(ABORT,'First observations are immutable; record revisions instead'); END;
    """)
    return db


def article_list():
    """Species from TCGdex candidates (matched products only), with study product counts."""
    doc = json.loads(CANDIDATES.read_text(encoding='utf8'))
    counts, dex_of = {}, {}
    for rec in doc['products'].values():
        if not rec['status'].startswith('matched'):
            continue
        for d, name in zip(rec.get('dex', []), rec.get('species_names', [])):
            if name.startswith('#'):
                continue
            title = name.replace(' ', '_')
            counts[title] = counts.get(title, 0) + 1
            dex_of[title] = d
    return sorted((t, dex_of[t], n) for t, n in counts.items())


def fetch(title, start, end, opener=urllib.request.urlopen):
    url = API.format(title=urllib.parse.quote(title, safe=''), start=start.strftime('%Y%m%d'),
                     end=end.strftime('%Y%m%d'))
    req = urllib.request.Request(url, headers={'User-Agent': agent(), 'Accept': 'application/json'})
    try:
        with opener(req, timeout=45) as r:
            raw = r.read(5_000_000)
        return 200, raw
    except urllib.error.HTTPError as e:
        if e.code == 404:          # no article or no views in range: an explicit, stored outcome
            return 404, b''
        raise


def store(db, title, start, end, status, raw, prospective):
    observed = now()
    items = json.loads(raw)['items'] if status == 200 else []
    sha = hashlib.sha256(raw).hexdigest() if raw else None
    with db:
        db.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?)', (title, str(start), str(end), observed, status, sha, len(items)))
        for it in items:
            day = dt.datetime.strptime(it['timestamp'][:8], '%Y%m%d').date().isoformat()
            views = int(it['views'])
            prior = db.execute('SELECT views FROM views WHERE title=? AND day=?', (title, day)).fetchone()
            if prior is None:
                late = (dt.date.fromisoformat(observed[:10]) - dt.date.fromisoformat(day)).days > LAG_DAYS
                db.execute('INSERT INTO views VALUES(?,?,?,?,?,?)',
                           (title, day, views, observed, int(late or not prospective), VERSION))
            elif prior[0] != views:
                db.execute('INSERT INTO revisions VALUES(?,?,?,?)', (title, day, views, observed))
    return len(items)


def run(start, end, prospective, pause=1.0, opener=urllib.request.urlopen, titles=None):
    db = connect()
    rows = titles or article_list()
    with db:
        db.executemany('INSERT OR IGNORE INTO articles VALUES(?,?,?,?)', [(t, str(d), n, now()) for t, d, n in rows])
    done = {t for (t,) in db.execute('SELECT title FROM requests WHERE start=? AND end=? AND status IN (200,404)',
                                       (str(start), str(end)))}
    total = missing = fetched = 0
    for i, (title, _, _) in enumerate(rows):
        if title in done:          # resume an interrupted run without repeating requests
            continue
        try:
            status, raw = fetch(title, start, end, opener)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print('Rate limited; stopping. Set RARITY_CONTACT and rerun later to continue.', flush=True)
                break
            raise
        total += store(db, title, start, end, status, raw, prospective)
        missing += status == 404
        fetched += 1
        if fetched % 100 == 0:
            print(i, title, total, flush=True)
        time.sleep(pause)
    print(f'{len(rows)} articles, {len(done)} already stored, {fetched} fetched, {total} day-rows, '
          f'{missing} without data', flush=True)
    db.close()


def covered(db, title):
    """Date ranges the API answered with data for this title. Inside them a missing day means zero
    views: the per-article endpoint omits days without views. A 404 (no such article) covers nothing."""
    return [(dt.date.fromisoformat(a), dt.date.fromisoformat(b), o[:10]) for a, b, o in db.execute(
        'SELECT start,end,fetched_utc FROM requests WHERE title=? AND status=200', (title,))]


def features(db, titles, origin, window=28):
    """Attention inputs for origin day t from rows available by then.
    The last usable day is t - LAG_DAYS for every row, and a prospective row must also have been
    observed before t. Returns {title: (log1p views on the last usable day, z-score of that value
    against the previous `window` days, usable flag)}."""
    t = dt.date.fromisoformat(origin)
    last = t - dt.timedelta(days=LAG_DAYS)
    days = [last - dt.timedelta(days=k) for k in range(window, -1, -1)]
    out = {}
    for title in titles:
        ranges = covered(db, title)
        if not all(any(a <= d <= b for a, b, _ in ranges) for d in days):
            out[title] = (None, None, False)
            continue
        got = dict(db.execute("""SELECT day,views FROM views WHERE title=? AND day BETWEEN ? AND ?
                                 AND (backfilled=1 OR first_observed_utc<?)""",
                              (title, str(days[0]), str(days[-1]), origin)).fetchall())
        series = [math.log1p(got.get(str(d), 0)) for d in days]
        base, now_ = series[:-1], series[-1]
        mean = sum(base)/len(base)
        sd = (sum((x-mean)**2 for x in base)/(len(base)-1))**.5
        out[title] = (now_, (now_-mean)/sd if sd > 0 else 0., True)
    return out


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'daily'
    today = dt.datetime.now(UTC).date()
    if mode == 'articles':
        for t, d, n in article_list():
            print(d, t, n)
    elif mode == 'backfill':
        run(dt.date.fromisoformat(sys.argv[2]), today - dt.timedelta(days=1), prospective=False)
    else:
        run(today - dt.timedelta(days=2), today - dt.timedelta(days=1), prospective=True)
