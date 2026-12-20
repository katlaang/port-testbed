import numpy as np
from fusion import fit,calibrate

REGIMES=['independent','drift','common']
if __name__=='__main__':
    p=fit()
    thresholds=np.stack([calibrate(p,r,78310+i) for i,r in enumerate(REGIMES)])
    np.savez('frozen.npz',centers=p[0],shift=p[1],scale=p[2],prior=p[3],thresholds=thresholds)
