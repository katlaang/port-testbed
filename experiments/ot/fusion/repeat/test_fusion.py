import unittest
import numpy as np
from process_v4 import CraneV4
from prelift import commit
from fusion import predict,fit,METHODS,LEVELS
from run import replay
from freeze import REGIMES


class FusionTests(unittest.TestCase):
    def test_missing(self):
        for x in (np.zeros((1,2)),np.array([[40,40,np.nan]])):
            with self.assertRaises(ValueError):
                predict(x,np.array([.3]),None,'independent')

    def test_no_alarm_equivalence(self):
        w=np.full((1,2,80),41.5)
        moves,held,t=replay(w,np.zeros_like(w,bool),np.array([3600]),True)
        self.assertFalse(held.any())
        self.assertTrue((t[moves]>=600).all())
        self.assertTrue(moves.any())

    def test_known_fault(self):
        _,prob,channels=predict(np.array([[40.5,41.7,40.5],[41.5,41.5,41.5]]),
                                np.array([.1,.1]),fit(),'drift')
        self.assertGreater(prob[0],.99)
        self.assertEqual(channels[0],1)
        self.assertLess(prob[1],.01)

    def test_model_replay(self):
        p=np.load('frozen.npz')
        model=tuple(p[k] for k in ('centers','shift','scale','prior'))
        for i,r in enumerate(REGIMES):
            d=np.load(r+'.npz')
            sd=np.repeat(d['s'],160)
            scores,prob,channel=predict(d['readings'],sd,model,r)
            self.assertTrue(np.allclose(d['integrity'],prob))
            self.assertTrue(np.array_equal(d['channel'],channel))
            recovered=scores>p['thresholds'][i,np.searchsorted(LEVELS,sd)]
            self.assertTrue(np.array_equal(recovered,d['decision'].reshape(-1,len(METHODS))))

    def test_against_tick_model(self):
        # Direct comparison of command requests and physical lift counters.
        for r in REGIMES:
            z=np.load(r+'.npz')
            ids=[0,300,600,900]
            w=z['w'][ids]
            end=z['end'][ids]
            for j in range(len(METHODS)):
                alarm=z['decision'][ids,:,: ,j]
                for incident in (False,True):
                    moves,holds,times=replay(w,alarm,end,incident)
                    for i in range(len(w)):
                        for k in range(2):
                            c=CraneV4('reference',w[i,k].tolist())
                            for t in range(end[i]):
                                if t==600 and incident:
                                    c.logic_tampered=True
                                if t-c.cycle_start==20:
                                    key=(i,k,c.index)
                                    self.assertEqual(times[key],t)
                                    _,veto=commit(c,t,bool(alarm[key]))
                                    self.assertEqual(veto,holds[key])
                                    self.assertEqual(c.lifting,moves[key])
                                else:
                                    c.step(t)
                            self.assertEqual(c.overload_lifts,(moves[i,k]&(w[i,k]>41)).sum())
