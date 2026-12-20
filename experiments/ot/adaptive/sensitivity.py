"""Post-hoc shared likelihood cutoff check. Does not change primary scores."""
from adaptive import predict
from challenge import CASES
from trial import replay
import numpy as np
import json

def check():
    f=np.load('model.npz')
    par=tuple(f['arr_'+str(i)] for i in range(7))
    out={}
    for case in CASES:
        z=np.load(case+'.npz')
        w,s,end,prior=(z[k] for k in ['w','s','end','prior'])
        scores=predict(z['readings'],np.repeat(s,2),par).reshape(*w.shape,-1)
        out[case]={'reviews':prior.reshape(4,300).sum(1).tolist()}
        for j,label in [(-3,'rule'),(-1,'AI')]:
            for k,cutlabel in [(-3,'rule'),(-1,'AI')]:
                d=scores[:,:,:,j]>f['cut'][k]
                moves,_,_=replay(w,d,end,True)
                _,holds,_=replay(w,d,end,False)
                held=holds.any((1,2))
                out[case][label+'@'+cutlabel]=dict(remaining=int((moves&(w>41)).sum()),
                    blocks=(held|prior).reshape(4,300).sum(1).tolist(),
                    guard=held.reshape(4,300).sum(1).tolist(),
                    overlap=(held&prior).reshape(4,300).sum(1).tolist())
    return out

if __name__=='__main__':
    print(json.dumps(check(),indent=2))
