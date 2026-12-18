"""Daily update: which days are filled and how a recovered day is stored. Synthetic, no network."""
import datetime as dt, json, sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
import py7zr
import daily
import prospective.core as core


def prices(*rows):
    return json.dumps(dict(success=True, errors=[], totalItems=len(rows), results=[
        dict(productId=p, subTypeName=s, marketPrice=x) for p, s, x in rows])).encode()


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)/'prospective'
        self.saved = daily.ROOT, core.ROOT, daily.fetch, daily.last_modified, daily.MIN_QUOTES
        daily.ROOT = core.ROOT = self.root
        daily.MIN_QUOTES = 2
        self.index = {(1, 'Holofoil'): (10, 500), (2, 'Normal'): (11, 500), (3, 'Normal'): (12, 600)}

    def tearDown(self):
        daily.ROOT, core.ROOT, daily.fetch, daily.last_modified, daily.MIN_QUOTES = self.saved
        self.tmp.cleanup()

    def archive(self, day, groups):
        path = Path(self.tmp.name)/f'prices-{day}.ppmd.7z'
        with py7zr.SevenZipFile(path, 'w') as z:
            for gid, blob in groups.items():
                z.writestr(blob, f'{day}/3/{gid}/prices')
            z.writestr(prices((9, 'Normal', 1.0)), f'{day}/1/77/prices')        # another game
        return path.read_bytes()

    def test_gaps(self):
        have = {'2026-12-17', '2026-12-19'}
        self.assertEqual(daily.gaps(have, dt.date(2026, 12, 21)), [dt.date(2026, 12, 18), dt.date(2026, 12, 20)])
        self.assertEqual(daily.gaps({'2026-12-17'}, dt.date(2026, 12, 17)), [])

    def test_parse_matches_group_and_skips_blanks(self):
        raw = self.archive('2026-12-18', {500: prices((1, 'Holofoil', 5.5), (2, 'Normal', None), (3, 'Normal', 9.0)),
                                          600: prices((4, 'Normal', 7.25))})
        path = Path(self.tmp.name)/'a.7z'
        path.write_bytes(raw)
        rows, total, files = daily.parse(dt.date(2026, 12, 18), path, self.index)
        # product 3 listed under the wrong group, an unknown product 4 and a missing market price are all skipped
        self.assertEqual(rows, [('2026-12-18', 10, 1, 'Holofoil', 5.5)])
        self.assertEqual((total, len(files)), (4, 2))

    def test_duplicate_quote_rejected(self):
        raw = self.archive('2026-12-18', {500: prices((1, 'Holofoil', 5.5), (1, 'Holofoil', 6.0))})
        path = Path(self.tmp.name)/'a.7z'
        path.write_bytes(raw)
        with self.assertRaises(ValueError):
            daily.parse(dt.date(2026, 12, 18), path, self.index)

    def test_fill_records_provenance(self):
        day = dt.date(2026, 12, 18)
        raw = self.archive(str(day), {500: prices((1, 'Holofoil', 5.5), (2, 'Normal', 3.0))})
        daily.fetch = lambda db, provider, url, *a, **k: raw
        daily.last_modified = lambda url: dt.datetime(2026, 12, 18, 20, 5, 1, tzinfo=dt.timezone.utc)
        with closing(core.connect()) as db:
            self.assertEqual(daily.fill(db, day, self.index), 2)
            b = db.execute('SELECT * FROM builds').fetchone()
            self.assertEqual((b['day'], b['stamp'], b['variants']), ('2026-12-18', '2026-12-18T20:05:01+0000', 2))
            self.assertIn('/archive/tcgplayer/prices-2026-12-18.ppmd.7z', b['source'])
            self.assertEqual(db.execute('SELECT count(*) FROM observations').fetchone()[0], 2)
            self.assertEqual(daily.gaps({r[0] for r in db.execute('SELECT day FROM builds')}, dt.date(2026, 12, 19)),
                             [dt.date(2026, 12, 17)])
        manifest = json.loads((self.root/'raw/2026-12-18/archive-manifest.json').read_text())
        self.assertTrue(manifest['recovered'])

    def test_reupload_keeps_stamp_inside_day(self):
        day = dt.date(2026, 12, 18)
        raw = self.archive(str(day), {500: prices((1, 'Holofoil', 5.5), (2, 'Normal', 3.0))})
        daily.fetch = lambda *a, **k: raw
        daily.last_modified = lambda url: dt.datetime(2027, 1, 3, 9, 0, tzinfo=dt.timezone.utc)
        with closing(core.connect()) as db:
            daily.fill(db, day, self.index)
            self.assertEqual(db.execute('SELECT stamp FROM builds').fetchone()[0], '2026-12-18T23:59:59+0000')

    def test_low_coverage_writes_nothing(self):
        day = dt.date(2026, 12, 18)
        raw = self.archive(str(day), {500: prices((1, 'Holofoil', 5.5))})
        daily.fetch = lambda *a, **k: raw
        daily.last_modified = lambda url: dt.datetime(2026, 12, 18, 20, 5, tzinfo=dt.timezone.utc)
        with closing(core.connect()) as db:
            with self.assertRaises(ValueError):
                daily.fill(db, day, self.index)
            self.assertEqual(db.execute('SELECT count(*) FROM builds').fetchone()[0], 0)



class Catcher:
    """A web server on this computer that records what the alerts send. No real service is contacted."""
    def __enter__(self):
        import http.server, threading
        seen = self.seen = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                seen.append((self.path, self.headers.get('Title'), self.rfile.read(n).decode()))
                self.send_response(200); self.end_headers()
            def log_message(self, *a):
                pass
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        return self

    def __exit__(self, *a):
        self.server.shutdown(); self.server.server_close()


class AlertTests(unittest.TestCase):
    def settings(self, body):
        import alerts
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/'alerts.local.json'
            f.write_text(body, encoding='utf8')
            return alerts.load(f)

    def test_settings_are_checked(self):
        self.assertEqual(self.settings('{}'), {})
        self.assertEqual(self.settings('not json'), {})
        self.assertEqual(self.settings('{"ntfy_topic":"rarity-labs-abc123"}'), {'ntfy': 'https://ntfy.sh/rarity-labs-abc123'})
        self.assertEqual(self.settings('\ufeff{"ntfy_topic":"rarity-labs-abc123"}'), {'ntfy': 'https://ntfy.sh/rarity-labs-abc123'})   # saved by PowerShell
        self.assertEqual(self.settings('{"ntfy_topic":"short"}'), {})                      # too easy to guess
        self.assertEqual(self.settings('{"ntfy_topic":"bad topic/../x"}'), {})
        self.assertEqual(self.settings('{"heartbeat_url":"http://example.com/x"}'), {})     # plain http only locally
        self.assertEqual(self.settings('{"heartbeat_url":"https://hc-ping.com/abc/"}'), {'heartbeat': 'https://hc-ping.com/abc'})
        self.assertEqual(self.settings('{"email":{"smtp_host":"smtp.x.org","username":"a"}}'), {})

    def test_failure_pushes_and_marks_heartbeat_failed(self):
        import alerts
        with Catcher() as c:
            cfg = {'ntfy': c.url+'/rarity-topic', 'heartbeat': c.url+'/ping'}
            sent = alerts.report(False, '2026-12-19', ['fill', 'forecast'], cfg, log=lambda m: None)
        self.assertEqual(sorted(sent), ['heartbeat', 'ntfy'])
        paths = {p: (t, b) for p, t, b in c.seen}
        self.assertIn('/ping/fail', paths)
        title, body = paths['/rarity-topic']
        self.assertEqual(title, 'Rarity Labs daily update failed')
        self.assertIn('2026-12-19', body)
        self.assertIn('fill, forecast', body)

    def test_success_only_pings_heartbeat(self):
        import alerts
        with Catcher() as c:
            sent = alerts.report(True, '2026-12-19', [], {'ntfy': c.url+'/t', 'heartbeat': c.url+'/ping'}, log=lambda m: None)
        self.assertEqual(sent, ['heartbeat'])
        self.assertEqual([p for p, _, _ in c.seen], ['/ping'])

    def test_broken_channel_never_raises(self):
        import alerts
        notes = []
        sent = alerts.report(False, 'd', ['x'], {'ntfy': 'http://127.0.0.1:9/none'}, log=notes.append)
        self.assertEqual(sent, [])
        self.assertTrue(notes and 'ntfy' in notes[0])

    def test_email(self):
        import alerts
        sent_mail = []
        class FakeSMTP:
            def __init__(self, host, port, timeout): self.host, self.port = host, port
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def starttls(self): self.tls = True
            def login(self, u, p): self.user = u
            def send_message(self, m): sent_mail.append((self.host, self.port, self.tls, m['To'], m['Subject']))
        real, alerts.smtplib.SMTP = alerts.smtplib.SMTP, FakeSMTP
        try:
            cfg = {'email': dict(host='smtp.x.org', port=587, username='me@x.org', password='app-pass', to='me@x.org')}
            self.assertEqual(alerts.report(False, 'd', ['score'], cfg, log=lambda m: None), ['email'])
        finally:
            alerts.smtplib.SMTP = real
        self.assertEqual(sent_mail, [('smtp.x.org', 587, True, 'me@x.org', 'Rarity Labs daily update failed')])


class DailyMainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = daily.ROOT, daily.update, daily.alerts.report
        daily.ROOT = Path(self.tmp.name)
        self.calls = []
        daily.alerts.report = lambda ok, day, failed, log=None: self.calls.append((ok, list(failed))) or []

    def tearDown(self):
        daily.ROOT, daily.update, daily.alerts.report = self.saved
        self.tmp.cleanup()

    def test_failed_step_alerts(self):
        daily.update = lambda: ['fill']
        self.assertEqual(daily.main(), 1)
        self.assertEqual(self.calls, [(False, ['fill'])])

    def test_crash_alerts(self):
        def boom():
            raise RuntimeError('ledger unreadable')
        daily.update = boom
        self.assertEqual(daily.main(), 1)
        self.assertEqual(self.calls, [(False, ['update'])])
        self.assertIn('Update stopped: RuntimeError', (daily.ROOT/'daily.log').read_text(encoding='utf8'))

    def test_success_reports_ok(self):
        daily.update = lambda: []
        self.assertEqual(daily.main(), 0)
        self.assertEqual(self.calls, [(True, [])])

    def test_second_run_is_refused(self):
        lock = daily.ROOT/'daily.lock'
        with lock.open('a+b') as first, lock.open('a+b') as second:
            self.assertTrue(daily.take_lock(first))
            self.assertFalse(daily.take_lock(second))


if __name__ == '__main__':
    unittest.main()
