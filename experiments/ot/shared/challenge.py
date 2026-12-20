import numpy as np
from model import platform
from challenge_base import readings as original
CASES=['alternating','persistent','reversal']


def readings(w,s,idx,rep):
    if idx==0:
        return original(w,s,2,rep+3)
    rng=np.random.default_rng(79170+idx+100*rep)
    n,k=w.shape
    t=np.arange(k)[None,:]+rng.integers(0,10,(n,1))
    sign=rng.choice([-1,1],(n,1))
    if idx==1:
        bias=sign*np.where((t//12)%2==0,.35,-.35)
    else:
        bias=sign*.38*np.sin(t*np.pi/15)
    return platform(rng,w,s,np.repeat(bias[:,:,None],2,axis=2))
