import datetime as dt
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from baselines import estimate, market_history, other_market, origin_features, save_forecasts
from explore import describe, horizon_profile
from panel import Panel, VALIDATION, validate_audit
from score import average_by_day, block_interval, direction, score_all


def fixture():
    # Deliberately small numerical example, isolated from the real study files.
    x = np.arange(150)
    values = np.column_stack([np.ones(150), 2 + .01*x,
                              5*np.exp(.001*x), 10+np.sin(.5*x), 30+.1*x])
    dates = [(VALIDATION+dt.timedelta(days=int(t)-70)).isoformat() for t in x]
    return Panel(dates, np.array([1,1,2,3,4]), np.array(['A','B','A','A','A']),
                 np.array(['Promo']*5), np.arange(5), values, np.ones_like(values,dtype=bool))


class ForecastTests(unittest.TestCase):
    def test_incomplete_audit_blocks_analysis(self):
        with self.assertRaises(ValueError):
            validate_audit({'full_validation_passed':False})

    def test_leave_product_out(self):
        r = np.array([1.,5.,2.,4.,np.nan])
        m = other_market(r, np.array([0,0,1,2,2]))
        np.testing.assert_allclose(m,[3.,3.,10/3,8/3,8/3])
        self.assertTrue(np.isnan(other_market(np.array([1.,2.]),np.array([0,0]))).all())

    def test_market_slope(self):
        peers = np.linspace(-.01,.02,60)[:,None]
        y = 2*peers+.003
        p = np.exp(np.cumsum(np.r_[0,y.ravel()]))[:,None]
        model = estimate(p,y,peers)
        self.assertAlmostEqual(model.market[0],2*np.mean(peers[-30:]))
        self.assertAlmostEqual(model.drift[0],np.mean(y[-30:]))
        self.assertAlmostEqual(p[-1,0]*np.exp(model.sma[0]),float(p[-7:].mean()))

    def test_future_independence(self):
        p = fixture()
        i, a = next(origin_features(p))
        p.prices[i+1:] *= 1000.
        _, b = next(origin_features(p))
        np.testing.assert_array_equal(a.returns(7), b.returns(7))
        np.testing.assert_array_equal(a.eligible, b.eligible)
        np.testing.assert_allclose(a.returns(7)[0],0.)
        np.testing.assert_allclose(a.returns(7)[:,0],0.)
        self.assertAlmostEqual(a.returns(7)[2,2],.007)

    def test_calendar_gaps(self):
        p = fixture()
        p.prices[p.split-10,2] = np.nan
        _, g = next(origin_features(p))
        self.assertFalse(g.eligible[2])
        self.assertTrue(g.eligible[0])
        prices = np.array([[1.,2.],[np.nan,2.],[1.,3.]])
        self.assertEqual(horizon_profile(prices,1)['pairs'],2)
        self.assertEqual(horizon_profile(prices,2)['pairs'],2)

    def test_day_weighting_and_bootstrap(self):
        a = average_by_day(np.array([1.,2.,6.]), np.array([0,1,1]))
        self.assertEqual(a.mean(),2.5)
        np.testing.assert_array_equal(direction(np.array([1e-14,0.,-1.,1.])),[0,0,-1,1])
        np.testing.assert_allclose(block_interval(np.ones(50),14),[1,1])

    def test_validation_roundtrip(self):
        p = fixture()
        p.prices[p.split+7,2] = np.nan
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            stats, daily = describe(p,out)
            self.assertEqual(stats['end'],'2025-12-31')
            folds = save_forecasts(p,out)
            results, _, _ = score_all(p,out,folds)
            self.assertEqual(len(results),20)
            self.assertEqual(len({row['pairs'] for row in results if row['horizon']==7}),1)
            self.assertTrue(all(row['target']<=p.dates[-1] for row in folds))
            first = next(f for f in folds if f['horizon']==7)
            self.assertEqual((first['forecasts'],first['scored'],first['unavailable_target']),(5,4,1))
            table = pq.read_table(out/'validation_7d.parquet')
            self.assertEqual(table['actual_usd'].null_count,1)
            self.assertEqual(len(table),sum(x['forecasts'] for x in folds if x['horizon']==7))
            for r in results:
                if r['model']=='Persistence':
                    self.assertAlmostEqual(r['flat'],r['direction'])
                    self.assertEqual(r['skill'],0.)


if __name__=='__main__':
    unittest.main()
