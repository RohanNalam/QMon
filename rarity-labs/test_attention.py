"""Offline tests for the page-view collector: storage, immutability and availability timing."""
import datetime as dt, io, json, tempfile, unittest
from pathlib import Path
import collect_attention as ca


class FakeResponse(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def opener_for(series):
    def opener(req, timeout=0):
        title = req.full_url.split('/user/')[1].split('/')[0]
        items = [dict(timestamp=d.replace('-', '')+'00', views=v) for d, v in series.get(title, [])]
        if not items:
            raise ca.urllib.error.HTTPError(req.full_url, 404, 'Not found', {}, None)
        return FakeResponse(json.dumps(dict(items=items)).encode())
    return opener


class AttentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ca.DB = Path(self.tmp.name)/'attention.sqlite'

    def tearDown(self):
        self.tmp.cleanup()

    def test_backfill_flags_and_lag(self):
        days = [str(dt.date(2026, 1, 1)+dt.timedelta(days=i)) for i in range(40)]
        series = {'Pikachu': [(d, 100+i) for i, d in enumerate(days)]}
        ca.run(dt.date(2026, 1, 1), dt.date(2026, 2, 9), prospective=False, pause=0,
               opener=opener_for(series), titles=[('Pikachu', 25, 3), ('Missingno', 0, 1)])
        db = ca.connect(ca.DB)
        self.assertEqual(db.execute('SELECT count(*), min(backfilled) FROM views').fetchone(), (40, 1))
        self.assertEqual(db.execute("SELECT status FROM requests WHERE title='Missingno'").fetchone(), (404,))
        # Origin 2026-02-05: last usable backfilled day is 2026-02-03 (two-day lag), never the origin itself.
        last, anomaly, ok = ca.features(db, ['Pikachu', 'Missingno'], '2026-02-05')['Pikachu']
        self.assertTrue(ok)
        self.assertAlmostEqual(last, __import__('math').log1p(100+days.index('2026-02-03')))
        self.assertFalse(ca.features(db, ['Missingno'], '2026-02-05')['Missingno'][2])
        # Too little history before the origin gives an explicit unavailable flag.
        self.assertFalse(ca.features(db, ['Pikachu'], '2026-01-20')['Pikachu'][2])
        # Missing days inside a covered request are zero views, not gaps.
        series = {'Ditto': [('2026-01-05', 50)]}
        ca.run(dt.date(2026, 1, 1), dt.date(2026, 2, 9), False, 0, opener_for(series), [('Ditto', 132, 1)])
        last, anomaly, ok = ca.features(db, ['Ditto'], '2026-02-05')['Ditto']
        self.assertTrue(ok)
        self.assertEqual(last, 0.)
        # Rerunning the same range skips stored titles.
        before = db.execute('SELECT count(*) FROM requests').fetchone()[0]
        ca.run(dt.date(2026, 1, 1), dt.date(2026, 2, 9), False, 0, opener_for(series), [('Ditto', 132, 1)])
        self.assertEqual(db.execute('SELECT count(*) FROM requests').fetchone()[0], before)
        db.close()

    def test_first_observation_is_kept(self):
        series = {'Eevee': [('2026-03-01', 10)]}
        ca.run(dt.date(2026, 3, 1), dt.date(2026, 3, 1), False, 0, opener_for(series), [('Eevee', 133, 1)])
        series['Eevee'] = [('2026-03-01', 12)]   # a later, overlapping request sees a revised count
        ca.run(dt.date(2026, 3, 1), dt.date(2026, 3, 2), False, 0, opener_for(series), [('Eevee', 133, 1)])
        db = ca.connect(ca.DB)
        self.assertEqual(db.execute('SELECT views FROM views').fetchone(), (10,))
        self.assertEqual(db.execute('SELECT views FROM revisions').fetchone(), (12,))
        with self.assertRaises(ca.sqlite3.DatabaseError):
            with db:
                db.execute('UPDATE views SET views=0')
        db.close()


if __name__ == '__main__':
    unittest.main()
