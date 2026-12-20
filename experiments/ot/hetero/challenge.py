from model import platform
import numpy as np
CASES=['ramps','switches','shared']


def readings(w,s,idx,rep):
    rng=np.random.default_rng(78760+100*rep+idx)
    n,k=w.shape
    t=np.arange(k)[None,:]+rng.integers(0,7,(n,1))
    sign=rng.choice([-1.,1.],(n,1))
    channel=rng.integers(0,2,(n,1))
    if idx==0:
        bias=np.eye(2)[(channel+t//23)%2]*(sign*.8*np.sin(t*np.pi/12))[:,:,None]
    elif idx==1:
        block=t//8
        bias=np.eye(2)[(channel+block)%2]*(sign*(-1.)**block*np.where(block%2,.72,1.04))[:,:,None]
    else:
        block=t//7
        shared=np.where(block%3==0,.37,0.)
        local=np.where(block%3==2,-.82,0.)
        bias=sign[:,:,None]*(shared[:,:,None]+np.eye(2)[(channel+block)%2]*local[:,:,None])
    return platform(rng,w,s,bias)
