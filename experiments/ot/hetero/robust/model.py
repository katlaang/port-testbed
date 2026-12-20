"""Synthetic weighing platform. No physical control or network interface."""
import numpy as np

METHODS=['load','current','weighted','static_rule','fast_rule','bayes','frozen','adaptive']
LEVELS=np.array([.1,.3,.6])
B=np.array([[0.,0.],[.9,0.],[-.9,0.],[0.,.9],[0.,-.9],[.55,.55],[-.55,-.55]])
PRIOR=np.array([.5,.1,.1,.1,.1,.05,.05])
T=.82*np.eye(7)+.18*PRIOR
G=9.81
FRAC=.8


def platform(rng,w,s,bias):
    # t*m/s² = kN. kN per ampere is a hypothetical servo constant.
    a=rng.uniform(-.35,.35,w.shape)
    r=rng.uniform(1.,8.,w.shape)
    noise=rng.normal(size=(*w.shape,4))*s[:,None,None]
    load=w+bias[:,:,0]+.70*noise[:,:,0]
    current=50+(FRAC*(w+bias[:,:,1])*(G+a)+r)/.5+7*noise[:,:,1]
    return np.stack([load,current,a+.09*noise[:,:,2],r+2.*noise[:,:,3]],axis=-1)


def inverse(raw):
    if raw.shape[-1]!=4 or not np.isfinite(raw).all() or (raw[...,2]<=-G).any():
        raise ValueError('unusable simulated measurements')
    l,i,a,r=raw.transpose(2,0,1)
    return np.stack([l,((i-50)*.5-r)/(FRAC*(G+a))],axis=2)


def development(seed,n,k):
    rng=np.random.default_rng(seed)
    s=rng.choice(LEVELS,n)
    w=np.where(rng.random((n,k))<.07,41.5,40.5)
    z=np.empty(w.shape,int)
    for j in range(k):
        new=rng.choice(7,n,p=PRIOR)
        z[:,j]=new if j==0 else np.where(rng.random(n)<.82,z[:,j-1],new)
    return platform(rng,w,s,B[z]*rng.uniform(.35,1.65,(n,k,1))),s,w,z


def fit():
    raw,s,w,z=development(78901,24000,42)
    residual=inverse(raw)-w[:,:,None]
    offsets=np.array([residual[z==j].mean(0) for j in range(7)])
    errors=residual-offsets[z]
    cov=np.array([[np.cov(errors[(z==j)&(s[:,None]==level)].T) for j in range(7)] for level in LEVELS])
    counts=np.bincount((z[:,:-1]*7+z[:,1:]).ravel(),minlength=49).reshape(7,7)
    return offsets,cov,np.bincount(z.ravel())/z.size,counts/counts.sum(1)[:,None],np.mean(w>41)


def filter_scores(raw,s,params=None):
    # For the analytic model, use first-order error propagation through
    # the current inversion at each observed acceleration and mass hypothesis.
    x=inverse(raw)
    n,k,_=x.shape
    offsets,cov,p,t,q=params if params is not None else (B,None,PRIOR,T,.07)
    prior=fast=p
    out=[]
    for j in range(k):
        obs=x[:,j]
        a=raw[:,j,2]
        logp=[]
        for mass in [40.5,41.5]:
            diff=obs[:,None,:]-offsets-mass
            u,v=diff.transpose(2,0,1)
            if cov is None:
                var=(3.5**2+2**2+(.09*FRAC*(mass+offsets[:,1]))**2)/(FRAC*(G+a[:,None]))**2
                A=.49*s[:,None]**2+(.65*B[:,0])**2/3
                D=var*s[:,None]**2+(.65*B[:,1])**2/3
                C=(.65**2/3)*B[:,0]*B[:,1]
            else:
                cv=cov[np.searchsorted(LEVELS,s)]
                A,C,D=cv[:,:,0,0],cv[:,:,0,1],cv[:,:,1,1]
            det=A*D-C*C
            ll=-.5*((D*u*u-2*C*u*v+A*v*v)/det+np.log(det))
            logp.append(ll)
        def marginal(ll,weights):
            mx=ll.max(1)
            return mx+np.log((np.exp(ll-mx[:,None])*weights).sum(1))
        def ratio(weights):
            return marginal(logp[1],weights)-marginal(logp[0],weights)
        out.append(np.column_stack([ratio(p),ratio(fast),ratio(prior)]))
        e=np.logaddexp(logp[0]+np.log1p(-q),logp[1]+np.log(q))
        like=np.exp(e-e.max(1)[:,None])
        def update(weights,T):
            post=weights*like
            return (post/post.sum(1)[:,None])@T
        prior=update(prior,t)
        fast=update(fast,.55*np.eye(7)+.45*p)
    return np.stack(out,axis=1)


def predict(raw,s,params):
    if not np.isin(s,LEVELS).all():
        raise ValueError('unrecognized measurement scale')
    x=inverse(raw)
    a=raw[:,:,2]
    var=(3.5**2+2**2+(.09*FRAC*41)**2)/(FRAC*(G+a))**2
    weighted=(x[:,:,0]*var+x[:,:,1]*.49)/(var+.49)
    simple=np.concatenate([x,weighted[:,:,None]],axis=2)
    simple=(simple-41)/s[:,None,None]
    return np.concatenate([simple,filter_scores(raw,s),filter_scores(raw,s,params)[:,:,[0,2]]],axis=2)


if __name__=='__main__':
    params=fit()
    maxima=[]
    for j in range(30):
        raw,s,w,_=development(78940+j,2000,42)
        scores=predict(raw,s,params)
        maxima.append(np.where((w<=41)[:,:,None],scores,-np.inf).reshape(1000,84,-1).max(1))
    cuts=np.quantile(np.vstack(maxima),.99995,axis=0,method='higher')
    np.savez('frozen.npz',*params,cut=cuts)
