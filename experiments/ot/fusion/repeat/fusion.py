"""Simulated three-channel, two-class load inference."""
import numpy as np
from scipy.special import logsumexp, expit

LEVELS=np.array([.1,.3,.6])
# component 0 is no additional shift. Other components identify sensor and sign.
D=np.vstack([np.zeros(3),np.eye(3),-np.eye(3)])
METHODS=['single','mean','median','closest','normalized','stratified','analytic','learned']


def sample(rng,w,s,regime):
    n=len(w)
    common=regime=='common'
    b=rng.normal(size=(n,1 if common else 3))
    x=w[:,None]+(b+rng.normal(size=(n,3))/np.sqrt(19))*s[:,None]/np.sqrt(2)
    faults=np.zeros(n,dtype=int)
    if regime=='drift':
        faults=rng.integers(1,7,n)*(rng.random(n)<.5)
        x+=1.2*D[faults]
    return x,faults


def fit():
    rng=np.random.default_rng(78301)
    parts=[]
    for regime in ('independent','drift'):
        w=rng.choice([40.5,41.5],90000)
        s=rng.choice(LEVELS,len(w))
        x,z=sample(rng,w,s,regime)
        parts.append((x,z,s,w))
    x,z,s,w=[np.concatenate(v) for v in zip(*parts)]
    centers=np.array([x[(w==a)&(z==0)].mean() for a in [40.5,41.5]])
    residual=x-centers[(w>41).astype(int),None]
    shift=(residual*D[z]).sum()/np.count_nonzero(z)
    sigma=np.std((residual-shift*D[z])/s[:,None])
    priors=np.bincount(z)/len(z)
    return centers,shift,sigma,priors


def likelihood(x,s,params):
    mu,shift,scale,prior=params
    component=[]
    for center in mu:
        v=x-center
        distance=(v*v).sum(1)[:,None]-2*shift*(v@D.T)+shift**2*(D*D).sum(1)
        component.append(np.log(prior)-distance/(2*(s[:,None]*scale)**2))
    alarm=logsumexp(component[1],axis=1)-logsumexp(component[0],axis=1)
    # Balanced class prior for integrity diagnostics.
    post=np.logaddexp(*component)
    post=np.exp(post-logsumexp(post,axis=1)[:,None])
    return alarm,1-post[:,0],(post[:,1:4]+post[:,4:]).argmax(1)


def predict(x,s,params,regime):
    if x.shape!=(len(s),3) or not np.isfinite(x).all() or not np.isin(s,LEVELS).all():
        raise ValueError('invalid sensor data')
    a,b,c=np.sort(x,axis=1).T
    mean=x.mean(1)
    learned,integrity,channel=likelihood(x,s,params)
    analytic=(mean-41)/s**2
    if regime=='drift':
        analytic=likelihood(x,s,([40.5,41.5],1.2,np.sqrt(10/19),np.array([.5]+[1/12]*6)))[0]
    return np.column_stack([x[:,0],mean,b,np.where(b-a<c-b,(a+b)/2,(b+c)/2),
                            (mean-41)/s,mean,analytic,learned]),integrity,channel


def calibrate(params,regime,seed):
    rng=np.random.default_rng(seed)
    groups=rng.choice(LEVELS,30000)
    maxima=[]
    for group in np.array_split(groups,100):
        s=np.repeat(group,80)
        x,_=sample(rng,np.full(len(s),40.5),s,regime)
        maxima.append(predict(x,s,params,regime)[0].reshape(-1,80,len(METHODS)).max(1))
    m=np.vstack(maxima)
    thresholds=np.tile(np.quantile(m,.9995,axis=0,method='higher'),(3,1))
    for i,g in enumerate(LEVELS):
        thresholds[i,5]=np.quantile(m[groups==g,5],.9995,method='higher')
    return thresholds
