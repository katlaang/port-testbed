"""Held-out measurement generators. Never imported by the prediction module."""
import numpy as np
CASES=['switch','ramp','shared']


def readings(w,s,index):
    rng=np.random.default_rng(78660+index)
    n,k=w.shape
    t=np.arange(k)[None,:]
    # Unknown offsets in time and sign, per crane.
    phase=rng.integers(0,9,(n,1))
    sign=rng.choice([-1.,1.],(n,1))
    channel=rng.integers(0,3,(n,1))
    g=rng.normal(size=(n,k,3))
    mean_noise=rng.normal(size=g.shape)/np.sqrt(19)
    if index==0:
        block=(t+phase)//9
        amp=sign*(-1.)**block*np.where(block%2==0,.85,1.35)
        shift=np.eye(3)[(channel+block)%3]*amp[:,:,None]
    elif index==1:
        angle=(t+phase)*np.pi/13
        shift=np.eye(3)[(channel+(t+phase)//26)%3]*(1.05*sign*np.sin(angle))[:,:,None]
    else:
        block=(t+phase)//8
        shared=(block%3==1)
        g=np.where(shared[:,:,None],g[:,:,:1],g)
        amp=sign*np.where(block%3==2,-.95,0.)
        shift=np.eye(3)[(channel+block)%3]*amp[:,:,None]
    return w[:,:,None]+(g+mean_noise)*s[:,None,None]/np.sqrt(2)+shift
