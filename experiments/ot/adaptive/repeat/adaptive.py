"""Causal finite-state fusion. Training and observation updates only."""
import numpy as np
from fusion import LEVELS,D
from scipy.special import logsumexp

# 0 independent, 1..6 one shifted sensor, 7 common offset
WEIGHTS=np.array([.4]+[.4/6]*6+[.2])
TRANS=.83*np.eye(8)+.17*WEIGHTS
METHODS=['mean','median','normalized','analytic','drift','pooled','filter','frozen','adaptive']


def develop(seed,n,k):
    rng=np.random.default_rng(seed)
    s=rng.choice(LEVELS,n)
    z=np.empty((n,k),int)
    for i in range(k):
        fresh=rng.choice(8,n,p=WEIGHTS)
        z[:,i]=fresh if i==0 else np.where(rng.random(n)<.83,z[:,i-1],fresh)
    w=np.where(rng.random((n,k))<.07,41.5,40.5)
    off=rng.normal(size=(n,k,3))
    off=np.where((z==7)[:,:,None],off[:,:,:1],off)
    x=w[:,:,None]+(off+rng.normal(size=off.shape)/np.sqrt(19))*s[:,None,None]/np.sqrt(2)
    x+=1.2*D[z%7]
    return x,s,w,z


def fit():
    x,s,w,z=develop(78501,6000,45)
    p=np.bincount(z.ravel(),minlength=8)/z.size
    T=np.bincount((8*z[:,:-1]+z[:,1:]).ravel(),minlength=64).reshape(8,8)
    centers=np.array([x[(w==a)&(z==0)].mean() for a in [40.5,41.5]])
    r=x-centers[(w>41).astype(int),None]
    shift=(r*D[z%7]).sum()/np.count_nonzero(z%7)
    e=(r-shift*D[z%7])/s[:,None,None]
    var=np.mean(e[z!=7]**2)
    cov=np.cov(e[z==7].T)
    return (p,T/T.sum(1)[:,None],centers,shift,var,cov,(w>41).mean())


def theory():
    return WEIGHTS,TRANS,np.array([40.5,41.5]),1.2,10/19,np.ones((3,3))/2+np.eye(3)/38,.07


def emissions(x,s,param):
    _,_,centers,shift,var,cov,_=param
    inv=np.linalg.inv(cov)
    scores=[]
    for center in centers:
        r=x-center
        dist=(r*r).sum(1)[:,None]-2*shift*(r@D.T)+shift**2*(D*D).sum(1)
        a=-.5*(dist/(s[:,None]**2*var)+3*np.log(var))
        c=-.5*(((r@inv)*r).sum(1)/s**2+np.linalg.slogdet(cov)[1])
        scores.append(np.column_stack([a,c]))
    return scores


def mix(a,b,prior):
    # Stable log likelihood ratio for the two load hypotheses.
    def weighted(v):
        m=v.max(1)
        return m+np.log((np.exp(v-m[:,None])*prior).sum(1))
    return weighted(b)-weighted(a)


def step(x,s,params,prior):
    a,b=emissions(x,s,params)
    base,T,_,_,_,_,q=params
    score=mix(a,b,prior)
    fixed=mix(a,b,base)
    evidence=np.logaddexp(a+np.log1p(-q),b+np.log(q))
    posterior=np.exp(evidence-evidence.max(1)[:,None])*prior
    posterior/=posterior.sum(1,keepdims=True)
    return score,fixed,posterior@T,a,b


def predict(x,s,trained):
    if x.ndim!=3 or x.shape[2]!=3 or not np.isfinite(x).all() or not np.isin(s,LEVELS).all():
        raise ValueError("invalid observation")
    law=theory()
    pa,pb=law[0],trained[0]
    out=[]
    for i in range(x.shape[1]):
        v=x[:,i]
        dyn,pool,pa,a,b=step(v,s,law,pa)
        adaptive,frozen,pb,_,_=step(v,s,trained,pb)
        drift=mix(a[:,:7],b[:,:7],np.array([.5]+[1/12]*6))
        avg=v.mean(1)-41
        out.append(np.column_stack([avg,np.median(v,axis=1)-41,avg/s,avg/s**2,
                                    drift,pool,dyn,frozen,adaptive]))
    return np.stack(out,axis=1)


def save():
    params=fit()
    maxima=[]
    for k in range(12):
        x,s,w,_=develop(78540+k,2000,42)
        scores=predict(x,s,params)
        safe=np.where((w<=41)[:,:,None],scores,-np.inf)
        maxima.append(safe.reshape(1000,84,-1).max(1))
    cut=np.quantile(np.vstack(maxima),.9995,axis=0,method='higher')
    np.savez('model.npz',*params,cut=cut)


if __name__=='__main__':
    save()
