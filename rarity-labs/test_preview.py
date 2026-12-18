"""Local read-only regression tests on published research files."""
import unittest
import datetime as dt
from pathlib import Path
import json
import re
from server import Archive, ROOT, FINAL, read, digest


@unittest.skipUnless((FINAL/'completed.json').exists(),'Needs private local archive')
class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive=Archive()

    def test_version(self):
        plan=read(ROOT/'confirmatory.lock.json')['plan']
        self.assertTrue(all(digest(ROOT/name)==sha for name,sha in plan['code'].items()))
        self.assertEqual(plan['validation_scores'],digest(ROOT/'data/research/experiments/validation.csv'))
        self.assertEqual(read(FINAL/'completed.json')['scores'],digest(FINAL/'results.csv'))

    def test_missing_forecast(self):
        a=self.archive
        v=next(idx for idx in a.products if idx not in a.snapshots[0][-1])
        self.assertFalse(a.forecasts(v))

    def test_series(self):
        a=self.archive
        v=a.default
        self.assertIn(v,[c['id'] for c in a.search('SWSH261')])
        card=a.card(v)
        self.assertEqual(len(card['history']),1043)
        self.assertEqual(len(set(r[0] for r in card['history'])),1043)
        self.assertEqual(card['history'][-1][0],a.end)
        basket=a.basket([v,v])
        self.assertEqual(len(basket),1)
        self.assertEqual(basket[0]['previous'],card['history'][-8][1])
        self.assertEqual(basket[0]['price'],card['history'][-1][1])
        self.assertEqual(basket[0]['forecasts'],card['forecasts'])
        self.assertEqual([r['h'] for r in card['forecasts']],[1,3,7,14,30])
        for f in card['forecasts']:
            self.assertEqual(f['values']['Persistence'],f['base'])
            self.assertEqual((dt.date.fromisoformat(f['day'])-dt.date.fromisoformat(a.end)).days,f['h'])
            self.assertLessEqual(f['values']['lower80'],f['values']['RHM'])
            self.assertLessEqual(f['values']['RHM'],f['values']['upper80'])
        json.dumps(card,allow_nan=False)

    def test_constraints(self):
        with self.assertRaises(KeyError):
            self.archive.card(-1)
        self.assertEqual(self.archive.search(' '),[])
        for c in self.archive.search('Pikachu'):
            self.assertIn('pikachu',self.archive.tokens[c['id']])

    def test_performance_page_data(self):
        r=self.archive.report
        self.assertEqual(len(r['models']),26)
        for sec in ['validation','test']:
            self.assertEqual(len(r[sec]),130)
            for h in ['1','3','7','14','30']:
                group=[m for m in r[sec] if m['horizon']==h]
                self.assertEqual(len({m['scored'] for m in group}),1)
                self.assertEqual(set(m['model'] for m in group),set(r['models']))
        self.assertEqual(len(r['paired']),12)
        self.assertEqual(len(r['simulation']),33)


from live_view import Live, LEDGER, quote_freshness


class PictureTests(unittest.TestCase):
    def test_index_and_urls(self):
        import tempfile
        from server import card_pictures, picture_url
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'card_images.json'
            self.assertEqual(card_pictures(f),set())
            f.write_text('{"with_image":[1,"2"]}',encoding='utf8')
            self.assertEqual(card_pictures(f),{1,2})
            f.write_text('{"with_image":5}',encoding='utf8')
            self.assertEqual(card_pictures(f),set())
        self.assertEqual(picture_url(285378),'https://tcgplayer-cdn.tcgplayer.com/product/285378_200w.jpg')

    def test_catalog_filter(self):
        import json, tempfile, card_images
        with tempfile.TemporaryDirectory() as d:
            day=Path(d)/'2026-12-17';day.mkdir()
            base=card_images.BASE
            rows=[dict(productId=1,imageCount=1,imageUrl=base+'1_200w.jpg'),
                  dict(productId=2,imageCount=0,imageUrl=base+'2_200w.jpg'),
                  dict(productId=3,imageCount=1,imageUrl='https://elsewhere.example/3.jpg'),
                  dict(productId=4,imageCount=1,imageUrl=base+'4_200w.jpg')]
            (day/'10.json').write_text(json.dumps(dict(results=rows)),encoding='utf8')
            (day/'11.json').write_text(json.dumps(dict(results=[{'name':'no id'}])),encoding='utf8')
            self.assertEqual(card_images.newest_catalog(Path(d)),day)
            self.assertEqual(card_images.pictured(day,{1,2,3}),{1})


class FreshnessTests(unittest.TestCase):
    def test_freshness(self):
        h=[['2026-01-01',5.,0],['2026-01-02',6.,0],['2026-01-03',None,0],['2026-01-04',6.,0],['2026-01-05',6.,0]]
        f=quote_freshness(h)
        self.assertEqual((f['unchanged_days'],f['changes'],f['last_day']),(3,1,'2026-01-05'))
        gap=quote_freshness([['2026-01-01',5.,0],['2026-01-02',None,0],['2026-01-03',6.,0]])
        self.assertEqual(gap['unchanged_days'],0)   # unknown when it changed inside the gap: count from first sighting
        self.assertIsNone(quote_freshness([['2026-01-01',4.,0],['2026-01-02',4.,0]])['unchanged_days'])
        self.assertEqual(quote_freshness([['2026-01-01',None,0]])['window'],0)


@unittest.skipUnless(LEDGER.exists() and (FINAL/'completed.json').exists(),'Needs private prospective ledger')
class LiveViewTests(unittest.TestCase):
    def test_live_card(self):
        a=Archive()
        r=Live().card(a.default,on=dt.date.fromisoformat(Live().current()['info']['origin'])+dt.timedelta(days=1))
        self.assertTrue(r['available'])
        self.assertTrue(r['model'].startswith('RHM-v2'))
        self.assertEqual(r['status'],'experimental')
        for f in r['forecasts']:
            self.assertLessEqual(f['q10'],f['q50'])
            self.assertLessEqual(f['q50'],f['q90'])
            self.assertTrue(0<=f['prob_up']<=1)
            self.assertEqual((dt.date.fromisoformat(f['day'])-dt.date.fromisoformat(r['origin'])).days,f['h'])
            self.assertGreater(f['day'],r['generated'][:10])          # every target was in the future
        self.assertEqual(len({f['base'] for f in r['forecasts']}),1)
        self.assertTrue(all(len(p)==30 for p in r['paths']))
        self.assertFalse(r['stale'])
        later=Live().card(a.default,on=dt.date.fromisoformat(max(f['day'] for f in r['forecasts']))+dt.timedelta(days=1))
        self.assertTrue(later['stale'] and later['expired'] and all(f['passed'] for f in later['forecasts']))
        self.assertFalse(r['expired'])
        json.dumps(dict(a.card(a.default),live=r),allow_nan=False)

    def test_missing_printing(self):
        r=Live().card(-5)
        self.assertFalse(r['available'])
        self.assertIn('reason',r)


class StatusTests(unittest.TestCase):
    """Freshness facts on a synthetic ledger: what opening the site a month later reports."""
    def setUp(self):
        import live_view, sqlite3, tempfile
        self.lv=live_view
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name)
        self.saved=live_view.LEDGER,live_view.RUNS
        live_view.LEDGER,live_view.RUNS=root/'ledger.sqlite',root/'runs'
        db=sqlite3.connect(live_view.LEDGER)
        db.executescript("""CREATE TABLE builds(day,source);CREATE TABLE releases(run,origin,generated,model);
            CREATE TABLE outcomes(run,h);CREATE TABLE jobs(job,started,finished,status,detail);
            CREATE TABLE observations(day,variant,product,printing,price)""")
        db.execute("INSERT INTO releases VALUES('r1','2026-12-17','2026-12-18T03:20:00+00:00','RHM-v2_test')")
        db.commit();db.close()
        (root/'runs'/'r1').mkdir(parents=True)
        frames=[dict(h=h,target=str(dt.date(2026,12,17)+dt.timedelta(days=h))) for h in range(2,31)]
        (root/'runs'/'r1'/'manifest.json').write_text(json.dumps(dict(frames=frames)))
    def tearDown(self):
        self.lv.LEDGER,self.lv.RUNS=self.saved
        self.tmp.cleanup()
    def run_sql(self,sql,rows):
        import sqlite3
        db=sqlite3.connect(self.lv.LEDGER)
        with db:db.executemany(sql,rows)
        db.close()
    def builds(self,*days,source='https://tcgcsv.com'):
        self.run_sql('INSERT INTO builds VALUES(?,?)',[(d,source) for d in days])
    def test_next_day(self):
        self.builds('2026-12-17')
        s=self.lv.status(dt.date(2026,12,18))
        self.assertEqual((s['missing_days'],s['lost_days'],s['next_forecast_day'],s['run']['expired']),([],[],None,False))
    def test_month_without_updates(self):
        self.builds('2026-12-17')
        s=self.lv.status(dt.date(2027,1,18))
        self.assertEqual(s['missing_days'][0],'2026-12-18')
        self.assertEqual(s['missing_days'][-1],'2027-01-16')          # Jan 17 is still the current build on Jan 18
        self.assertEqual(s['build_age_days'],32)
        self.assertIsNone(s['next_forecast_day'])                      # every missed day can still be recovered
        r=s['run']
        self.assertTrue(r['expired'])
        self.assertEqual((r['passed'],r['waiting'],r['unscorable'],r['scored']),(29,29,0,0))
    def test_lost_day(self):
        self.builds('2026-12-17','2026-12-18','2026-12-21')
        self.builds('2026-12-20',source='https://tcgcsv.com/archive/tcgplayer/prices-2026-12-20.ppmd.7z')
        self.run_sql('INSERT INTO jobs VALUES(?,?,?,?,?)',[('fill','2026-12-22T01:00','2026-12-22T01:01','ok','lost 2026-12-19 recovered 2026-12-20 15000')])
        s=self.lv.status(dt.date(2026,12,22))
        self.assertEqual((s['missing_days'],s['lost_days'],s['recovered_days']),(['2026-12-19'],['2026-12-19'],1))
        self.assertEqual(s['next_forecast_day'],'2027-01-19')
        self.assertEqual((s['run']['unscorable'],s['run']['waiting']),(1,0))
    def test_quotes_after_archive(self):
        self.builds('2026-12-17','2026-12-19')
        self.run_sql('INSERT INTO observations VALUES(?,?,?,?,?)',[('2026-12-17',7,1,'Normal',2.5),('2026-12-19',8,2,'Normal',9.0)])
        self.assertEqual(self.lv.quotes(7,'2026-12-16'),[['2026-12-17',2.5],['2026-12-18',None],['2026-12-19',None]])
        self.assertEqual(self.lv.quotes(7,'2026-12-19'),[])
    def test_preview_date(self):
        import os
        os.environ['RARITY_TODAY']='2027-01-18'
        try:self.assertEqual(self.lv.today(),dt.date(2027,1,18))
        finally:del os.environ['RARITY_TODAY']


class PrivacyTests(unittest.TestCase):
    """The public site must not describe the owner's computer, and must not record visitors' requests."""
    LOCAL=re.compile(re.escape(Path.home().name)+r'|[A-Z]:[\\/]|Users[\\/]|OneDrive|Task Scheduler|pythonw|\.venv|daily\.py|server\.py|PowerShell|QMon folder',re.I)
    def test_served_pages(self):
        from server import FILES
        for route,(path,kind) in FILES.items():
            if kind in ('text/html','text/javascript','text/css') and route!='/echarts.js':
                text=path.read_text(encoding='utf8')
                self.assertEqual(self.LOCAL.findall(text),[],route)
                self.assertEqual(re.findall(r'[\w.+-]+@[\w-]+\.[a-z]{2,}',text),[],route)
    def test_contact_from_local_settings(self):
        import tempfile, server
        from server import Handler
        h=Handler.__new__(Handler)
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'site.local.json'
            old=server.SITE;server.SITE=f
            try:
                self.assertEqual(h.site_settings(),{})
                f.write_text('{"contact_email":" someone@example.org "}',encoding='utf8')
                self.assertEqual(h.site_settings(),{'contact_email':'someone@example.org'})
                f.write_text('{"abstract_url":"https://doi.org/10.1/abc","contact_email":"x"}',encoding='utf-8-sig')
                self.assertEqual(h.site_settings(),{'abstract_url':'https://doi.org/10.1/abc'})
                for link in ('http://doi.org/x','javascript:alert(1)','https://a.org/x y','https://'+'a'*600+'.org'):
                    f.write_text(json.dumps({'abstract_url':link}),encoding='utf8')
                    self.assertEqual(h.site_settings(),{},link)
                for bad in ('"not an email"','{"contact_email":"a@b.org?cc=x@y.org"}','[1]','{'):
                    f.write_text(bad,encoding='utf8')
                    self.assertEqual(h.site_settings(),{},bad)
            finally:server.SITE=old
    def test_paper_and_report_not_served(self):
        from server import FILES
        self.assertFalse({'/paper','/report'}&set(FILES))
        self.assertTrue(all(str(path).startswith(str(Path('web').resolve())) or 'web' in path.parts for path,_ in FILES.values()))
    def test_public_hosts(self):
        import importlib, os, server
        old=os.environ.get('RARITY_PUBLIC_HOSTS')
        os.environ['RARITY_PUBLIC_HOSTS']=' RarityLabs.example , www.raritylabs.example '
        try:
            importlib.reload(server)
            self.assertIn('raritylabs.example',server.HOSTS)
            self.assertIn('www.raritylabs.example',server.HOSTS)
            self.assertIn(f'127.0.0.1:{server.PORT}',server.HOSTS)
            self.assertNotIn('evil.example',server.HOSTS)
        finally:
            if old is None:os.environ.pop('RARITY_PUBLIC_HOSTS',None)
            else:os.environ['RARITY_PUBLIC_HOSTS']=old
            importlib.reload(server)
        self.assertEqual(server.HOSTS,{f'127.0.0.1:{server.PORT}',f'localhost:{server.PORT}'})
    def test_requests_not_logged(self):
        import io, contextlib
        from server import Handler
        h=Handler.__new__(Handler)
        err=io.StringIO()
        with contextlib.redirect_stderr(err):
            h.log_message('"%s" %s %s','GET /api/basket?ids=1,2 HTTP/1.1','200','-')
        self.assertEqual(err.getvalue(),'')

