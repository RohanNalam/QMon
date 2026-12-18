import datetime as dt
import json
from pathlib import Path
import unittest
import numpy as np
from dataclasses import replace

from network import build_graph, neighbors, news, normalize
from test_analysis import fixture
from financial import finance
from check_design import train_mask
from research_models import combine,weights,calibrate,MIX,SUB,matrix
from panel import HORIZONS
from collect_tone import parse
import zipfile, io


class ProtocolTests(unittest.TestCase):
    def test_maturity(self):
        for h in HORIZONS:
            self.assertEqual(np.flatnonzero(train_mask(np.arange(150),h,120))[-1],119-h)
    def test_no_self_edges(self):
        v,n=neighbors(np.zeros(4,dtype=int),np.array([1,1,2,3]),np.array([2.,3.,7.,1.]),np.array([True,True,True,False]))
        np.testing.assert_allclose(v[:3],[7,7,2.5])
        np.testing.assert_array_equal(n[:3],[1,1,2])
    def test_event_lag_and_decay(self):
        d=dt.date(2025,1,1)
        notices=[dict(published=str(d),scheduled_release='2025-02-01',entities=['Alpha'],
                      url='https://press.pokemon.com/en/example',group_id=77)]
        days=[str(d+dt.timedelta(days=i)) for i in range(40)]
        a=np.array(list(news(notices,days,np.array(['alpha','beta']),np.array([1,77]))))
        self.assertEqual(a[0].sum(),0.)
        self.assertEqual(a[1,0,0],1.)
        self.assertEqual(a[8,0,0],.5)
        self.assertEqual(a[29].sum(),0.)
        self.assertEqual(a[32,1,1],1.)
    def test_perturb_all_future_inputs(self):
        p=fixture()
        tags=np.array(['a','a','b','a','b'])
        x,_=finance(p)
        g,_=build_graph(p,tags,[])
        a=matrix(p.prices,x,g,75,np.arange(5))
        p.prices[76:]*=5
        p.prices[83:99,2]=np.nan
        xx,_=finance(p)
        gg,_=build_graph(p,tags,[])
        np.testing.assert_array_equal(x[:76],xx[:76])
        np.testing.assert_array_equal(g[:76],gg[:76])
        np.testing.assert_array_equal(a,matrix(p.prices,xx,gg,75,np.arange(5)))
    def test_weights_and_ablations(self):
        out={key:np.arange(30)/100 for key in [*MIX,*SUB.values()]}
        out['Persistence']=np.zeros(30)
        w=weights(out,out['Persistence'],np.arange(30))
        self.assertAlmostEqual(w.sum(),1.)
        self.assertTrue(np.all(w>=0))
        self.assertGreater(w[0],.99)
        self.assertIn('RHM_no_graph',combine(out,w))
    def test_tone_parsing(self):
        row=[b'']*27
        row[2]=b'1'
        row[4]=b'https://example.org/pokemon-tcg-price'
        row[15]=b'-2.5,1,2'
        row[26]=b'<PAGE_TITLE>Pokemon TCG</PAGE_TITLE>'
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            z.writestr('test.csv',(b'\t'.join(row)+b'\n')*2)
        n,hits=parse(buf.getvalue())
        self.assertEqual((n,len(hits)),(1,1))
        self.assertEqual(hits[0][1:],(-2.5,'Pokemon TCG'))
