import json
import sqlite3
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import ingest
import history
import download
from quality import classify
from verify_pilot import verify

DAY='2024-02-08'

def payload(*rows):
    return json.dumps(dict(success=True,results=rows)).encode()

def card(pid=1,price=1.25,printing='Normal'):
    return dict(productId=pid,subTypeName=printing,marketPrice=price)

class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.executescript(history.SCHEMA)
        self.db.executescript("""
            INSERT INTO sets VALUES(1,'A',NULL),(2,'B',NULL);
            INSERT INTO cards VALUES(1,1,'A','1','Rare',NULL,'2024'),
                                    (2,2,'B','2','Promo',NULL,'2024');
            INSERT INTO excluded VALUES(3,1,'code');
        """)

    def tearDown(self):
        self.db.close()

    def commit(self,files):
        return history.commit_day(self.db,{1,2},DAY,('a'*64,files,1.1))

    def test_pilot(self):
        self.assertEqual(verify()['all_price_rows'],[[910]])

    def test_source_validation(self):
        for x in (-1,True,float('nan'),float('inf'),'2'):
            with self.assertRaises(ValueError):
                ingest.money(x)
        for data in ({'results':[]},{'success':True,'results':[],'totalItems':2},
                     {'success':True,'results':[],'errors':['failure']}):
            with self.assertRaises(ValueError):
                ingest.items(json.dumps(data))

    def test_atomic_failure_then_retry(self):
        for bad in (payload(card(2,-1)),payload(card(2),card(2)),payload(card(3),card(3))):
            with self.assertRaises(ValueError):
                self.commit({1:payload(card()),2:bad})
            for table in ('archives','checked','prices','imports','unmatched'):
                self.assertEqual(self.db.execute('SELECT count(*) FROM '+table).fetchone(),(0,))
        self.assertEqual(self.commit({1:payload(card()),2:payload(card(2))}),(2,0))

    def test_missing_and_nulls(self):
        batch=payload(card(1,None),card(1,0,'Holofoil'),card(3),card(4),card(2))
        self.assertEqual(self.commit({1:batch}),(2,3))
        self.assertEqual(self.db.execute('SELECT count(market),sum(market) FROM prices').fetchone(),(1,0))
        self.assertEqual(self.db.execute('SELECT status FROM imports WHERE group_id=2').fetchone(),('group_missing',))
        self.assertEqual({x[0] for x in self.db.execute('SELECT reason FROM unmatched_reasons')},
                         {'code','absent from catalog','different catalog group'})

    def test_resume_preserves_existing_and_daily(self):
        raw=payload(card())
        with self.db:
            ingest.import_group(self.db,DAY,1,raw,history.SOURCE)
            ingest.import_group(self.db,DAY,1,payload(card(1,2)),'TCGCSV daily snapshot')
        with self.assertRaises(ValueError):
            self.commit({1:payload(card(1,3))})
        self.assertEqual(self.commit({1:raw}),(1,0))
        self.assertEqual(self.db.execute('SELECT market FROM historical_prices').fetchall(),[(1.25,)])
        self.assertEqual(self.db.execute('SELECT count(*) FROM prices').fetchone(),(2,))

    def test_cache_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.7z'
            p.write_bytes(b'cached')
            sha=p.with_suffix('.7z.sha256')
            sha.write_text(download.digest(b'cached'))
            c=download.Client()
            with patch.object(c.conn,'request',side_effect=AssertionError('network')):
                self.assertEqual(c.get('never',p),b'cached')
                p.write_bytes(b'corrupt')
                with self.assertRaises(ValueError):
                    c.get('never',p)

    def test_window(self):
        self.assertEqual(len(list(ingest.day_range(download.START,download.END))),1043)

    def test_cohort(self):
        rule=json.loads(Path('cohort.json').read_bytes())
        self.assertEqual(classify(rule,1,'Pikachu','Rare',1,'Normal')[0],0)
        self.assertEqual(classify(rule,1,'Pikachu','Rare',1,'Reverse Holofoil')[0],1)
        self.assertEqual(classify(rule,2,'Basic Water Energy','Promo',1,'Normal')[0],0)
        rule['overrides']['1|Normal']=True
        self.assertEqual(classify(rule,1,'Pikachu','Rare',1,'Normal')[0],1)

if __name__=='__main__':
    unittest.main()
