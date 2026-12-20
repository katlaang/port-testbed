import unittest
import json
import numpy as np
from adaptive import predict,fit,develop,METHODS,theory
from trial import replay
from challenge import CASES
from process_v4 import CraneV4
from prelift import commit
from audit import audit


class AdaptiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with np.load('model.npz') as f:
            cls.params=tuple(f['arr_'+str(j)] for j in range(7))
            cls.cut=f['cut']

    def test_fit_reproducible(self):
        for a,b in zip(fit(),self.params):
            np.testing.assert_allclose(a,b)

    def test_never_looks_ahead(self):
        x,s,_,_=develop(923,30,20)
        y=x.copy()
        y[:,9:]+=5.
        np.testing.assert_array_equal(predict(x,s,self.params)[:,:9],predict(y,s,self.params)[:,:9])

    def test_no_history_equals_static(self):
        x,s,_,_=develop(46,50,5)
        p=predict(x,s,self.params)
        np.testing.assert_allclose(p[:,0,-1],p[:,0,-2])
        np.testing.assert_allclose(p[:,0,-3],p[:,0,-4])
        self.assertGreater(np.abs(p[:,1:,-1]-p[:,1:,-2]).max(),.01)

    def test_same_law_gives_same_filter(self):
        x,s,_,_=develop(9,10,25)
        p=predict(x,s,theory())
        np.testing.assert_allclose(p[:,:,-1],p[:,:,-3])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            predict(np.full((1,2,3),np.nan),np.array([.3]),self.params)

    def test_scores(self):
        with open('report.json') as f:
            self.assertEqual(json.load(f),audit())

    def test_replay(self):
        for name in CASES:
            with np.load(name+'.npz') as z:
                w=z['w']
                p=predict(z['readings'],np.repeat(z['s'],2),self.params)
                d=(p>self.cut).reshape(*w.shape,-1)
                np.testing.assert_array_equal(d,z['decision'])
                with open(name+'.jsonl') as f:
                    rows=[json.loads(l) for l in f]
                for j in range(len(METHODS)):
                    alarms=d[:,:,:,j]
                    for incident in (False,True):
                        moves,holds,times=replay(w,alarms,z['end'],incident)
                        for i in range(1200):
                            row=rows[j*1200+i]
                            if incident:
                                self.assertEqual(row['remaining'],int((moves[i]&(w[i]>41)).sum()))
                            else:
                                self.assertEqual(row['combined'],int(holds[i].any() or z['prior'][i]))
                        for i in (0,300,600,900):
                            for k in range(2):
                                c=CraneV4('check',w[i,k].tolist())
                                for t in range(z['end'][i]):
                                    if t==600 and incident:
                                        c.logic_tampered=True
                                    if t-c.cycle_start==20:
                                        key=(i,k,c.index)
                                        self.assertEqual(times[key],t)
                                        _,veto=commit(c,t,bool(alarms[key]))
                                        self.assertEqual(veto,holds[key])
                                        self.assertEqual(c.lifting,moves[key])
                                    else:
                                        c.step(t)
                                self.assertEqual(c.overload_lifts,(moves[i,k]&(w[i,k]>41)).sum())
