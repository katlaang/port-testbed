import start
import unittest
import json,gzip
from pathlib import Path
import numpy as np
import shared_model as sm
from model import development
from trial import replay
from process_v4 import CraneV4
from prelift import commit
from challenge import CASES
from audit import audit


class Shared(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prob=hasattr(sm,'CUT')
        cls.params=sm.fit() if cls.prob else sm.train()
        native=np.load(start.BASE/'frozen.npz')['cut'][2]
        cls.cut=np.array([native]+[sm.CUT]*(len(sm.METHODS)-1)) if cls.prob else native

    def test_future_invariance(self):
        raw,s,_,_=development(81627,50,30)
        changed=raw.copy()
        changed[:,13:,0]+=2.
        a,b=[sm.predict(x,s,self.params) for x in (raw,changed)]
        np.testing.assert_allclose(a[:,:13],b[:,:13])

    def test_boundary(self):
        x=np.broadcast_to(self.cut,(5,len(sm.METHODS)))
        self.assertFalse(np.any(x>self.cut))
        self.assertTrue(np.all(np.nextafter(x,np.inf)>self.cut))

    def test_report(self):
        with open('report.json') as f:
            expected=json.load(f)
        for tag in expected:
            self.assertEqual([audit(rep,tag) for rep in range(2)],expected[tag])

    def test_records(self):
        for rep in range(2):
            for case in CASES:
                stem=str(rep)+case
                with np.load(stem+'.npz') as z:
                    s,w,raw,end,prior=[z[k] for k in ['s','w','readings','end','prior']]
                    scores=sm.predict(raw,np.repeat(s,2),self.params)
                    np.testing.assert_allclose(scores,z['scores'])
                decisions=(scores>self.cut).reshape(*w.shape,-1)
                with gzip.open(stem+'-main.jsonl.gz','rt') as f:
                    rows=[json.loads(l) for l in f]
                for j in range(len(sm.METHODS)):
                    d=decisions[:,:,:,j]
                    for incident in (False,True):
                        m,h,t=replay(w,d,end,incident)
                        for i in range(1200):
                            row=rows[j*1200+i]
                            if incident:
                                self.assertEqual(row['remaining'],int((m[i]&(w[i]>41)).sum()))
                            else:
                                self.assertEqual(row['combined'],int(h[i].any() or prior[i]))
                        for i in (0,300,600,900):
                            for k in (0,1):
                                c=CraneV4('reference',w[i,k].tolist())
                                for tick in range(end[i]):
                                    if tick==600 and incident:
                                        c.logic_tampered=True
                                    if tick-c.cycle_start==20:
                                        key=(i,k,c.index)
                                        self.assertEqual(t[key],tick)
                                        _,veto=commit(c,tick,bool(d[key]))
                                        self.assertEqual(veto,h[key])
                                        self.assertEqual(c.lifting,m[key])
                                    else:
                                        c.step(tick)
                                self.assertEqual(c.overload_lifts,(m[i,k]&(w[i,k]>41)).sum())
