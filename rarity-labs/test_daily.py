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


if __name__ == '__main__':
    unittest.main()
