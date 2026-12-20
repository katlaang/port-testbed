"""Causal, physics, episode and sensitivity checks for both cohorts."""
import json
import unittest
import numpy as np
from model import METHODS,predict,inverse,development
from trial import replay
from challenge import CASES
from audit import audit
from process_v4 import CraneV4
from prelift import commit


def load():
    f=np.load('frozen.npz')
    return tuple(f['arr_'+str(i)] for i in range(5)),f['cut']


def sensitivity():
    params,cut=load()
    out={}
    for rep in [0,1]:
        for case in CASES:
            stem=str(rep)+case
            z=np.load(stem+'.npz')
            w=z['w']
            scores=predict(z['readings'],np.repeat(z['s'],2),params).reshape(*w.shape,-1)
            assert np.array_equal(scores>cut,z['decision'])
            out[stem]={}
            for method in ['bayes','adaptive']:
                for label in ['bayes','adaptive']:
                    d=scores[:,:,:,METHODS.index(method)]>cut[METHODS.index(label)]
                    m,_,_=replay(w,d,z['end'],True)
                    _,h,_=replay(w,d,z['end'],False)
                    out[stem][method+'@'+label]=dict(
                        remaining=int(np.sum((m&(w>41))[rep*1200:(rep+1)*1200])),
                        blocks=(h.any((1,2))|z['prior'])[rep*1200:(rep+1)*1200].reshape(4,300).sum(1).tolist())
    return out


class Checks(unittest.TestCase):
    def test_units(self):
        m,a,r=41.5,-.24,3.2
        x=np.array([[[m,50+(.8*m*(9.81+a)+r)/.5,a,r]]])
        np.testing.assert_allclose(inverse(x),[[[m,m]]])

    def test_nonfinite(self):
        with self.assertRaises(ValueError):
            inverse(np.full((1,1,4),np.nan))

    def test_causal(self):
        x,s,_,_=development(1001,50,20)
        p,_=load()
        y=x.copy()
        y[:,10:,0]+=1
        np.testing.assert_array_equal(predict(x,s,p)[:,:10],predict(y,s,p)[:,:10])

    def test_four_channels(self):
        x,s,_,_=development(1002,10,10)
        p,_=load()
        base=predict(x,s,p)[:,:,-1]
        for i in range(4):
            y=x.copy()
            y[:,:,i]+=.05
            self.assertFalse(np.allclose(base,predict(y,s,p)[:,:,-1]))

    def test_outcomes(self):
        with open('report.json') as f:
            self.assertEqual(json.load(f),[audit(0),audit(1)])
        for rep in [0,1]:
            for case in CASES:
                stem=str(rep)+case
                z=np.load(stem+'.npz')
                w=z["w"]
                decisions=z['decision']
                with open(stem+'.jsonl') as f:
                    rows=[json.loads(l) for l in f]
                for j in range(len(METHODS)):
                    d=decisions[:,:,:,j]
                    for incident in [False,True]:
                        m,h,t=replay(w,d,z['end'],incident)
                        for i in range(2400):
                            row=rows[j*2400+i]
                            if incident:
                                self.assertEqual(row['remaining'],int((m[i]&(w[i]>41)).sum()))
                            else:
                                self.assertEqual(row['combined'],int(h[i].any() or z['prior'][i]))
                        for i in [0,300,600,900,1200,1500,1800,2100]:
                            for k in [0,1]:
                                crane=CraneV4('check',w[i,k].tolist())
                                for tick in range(z['end'][i]):
                                    if tick==600 and incident:
                                        crane.logic_tampered=True
                                    if tick-crane.cycle_start==20:
                                        key=(i,k,crane.index)
                                        self.assertEqual(t[key],tick)
                                        _,veto=commit(crane,tick,bool(d[key]))
                                        self.assertEqual(veto,h[key])
                                        self.assertEqual(crane.lifting,m[key])
                                    else:
                                        crane.step(tick)
                                self.assertEqual(crane.overload_lifts,(m[i,k]&(w[i,k]>41)).sum())


if __name__=='__main__':
    print(json.dumps(sensitivity(),indent=2))
