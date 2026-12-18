import unittest
import numpy as np
from extensions.proposals import pulse,attention,residual_fit,neighbors


class PrototypeTests(unittest.TestCase):
    def test_causal(self):
        a=np.arange(20.)
        args=(a,a+1,a,a-1,a,a+1)
        np.testing.assert_allclose(residual_fit(*args,21),[1,0],atol=1e-10)
        with self.assertRaises(ValueError):
            residual_fit(*args,20)

    def test_exclusions(self):
        r=neighbors([1,1,2],{'artist':[{1},{1},{1}]},np.tile(np.arange(120.)[:,None],(1,3)),0)
        self.assertEqual(r,{'artist':{2:1.},'correlation':{2:1.}})

    def test_decay(self):
        a=np.array([1.,0])
        b=pulse(np.zeros(2),a,[np.eye(2)[::-1]],[1.],alpha=1)
        self.assertTrue(b[0]==0 and 0<b[1]<1)
        with self.assertRaises(ValueError):
            pulse(a,a,[np.ones((2,2))],[1.])

    def test_news(self):
        self.assertEqual(attention([('a',2,None,1),('a',2,1,2),('b',2,1,3)],2),{2:(1,None)})
