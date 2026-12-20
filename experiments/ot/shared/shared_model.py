"""Simulation-only common mode bias estimators, units in tonnes."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from model import inverse, platform, LEVELS, FRAC, G

METHODS=['weighted','median','ewma','fast_bayes','bayes','static_ml','adaptive']
CAP=.4


def measurements(raw):
    x=inverse(raw)
    var=(3.5**2+2**2+(.09*FRAC*41)**2)/(FRAC*(G+raw[:,:,2]))**2
    weight=var/(var+.49)
    m=x[:,:,0]*weight+x[:,:,1]*(1-weight)
    return m, x[:,:,0]-x[:,:,1],weight


def features(m,d,s):
    # Three trailing windows excluding the current observation.
    v=m-40.5
    cols=[v,d,np.broadcast_to(s[:,None],m.shape)]
    history=[]
    for length in (1,4,9):
        pad=np.pad(np.clip(v,-.6,.6),((0,0),(length,0)))
        window=np.lib.stride_tricks.sliding_window_view(pad,length,axis=1)[:,:-1]
        history.extend([np.median(window,axis=2),window.mean(2),window.std(2)])
    prior=np.zeros_like(m)
    for j in range(1,m.shape[1]):
        prior[:,j]=.65*prior[:,j-1]+.35*np.clip(v[:,j-1],-.6,.6)
    history.append(prior)
    return np.stack(cols+history,axis=-1)


def train():
    rng=np.random.default_rng(79101)
    n,k=7000,40
    s=rng.choice(LEVELS,n)
    w=np.where(rng.random((n,k))<.07,41.5,40.5)
    offsets=np.zeros((n,k,2))
    common=np.zeros((n,k))
    for j in range(k):
        change=rng.random(n)<.16 if j else np.ones(n,bool)
        kind=rng.choice(4,n,p=[.25,.45,.15,.15])
        c=(kind==1)*rng.uniform(-.45,.45,n)
        local=rng.uniform(-.9,.9,(n,1))*(kind[:,None]==np.array([2,3]))
        offsets[:,j]=np.where(change[:,None],c[:,None]+local,offsets[:,j-1])
        common[:,j]=np.where(change,c,common[:,j-1])
    raw=platform(rng,w,s,offsets)
    m,d,_=measurements(raw)
    v=features(m,d,s)
    return [HistGradientBoostingRegressor(max_iter=110,max_leaf_nodes=23,min_samples_leaf=90,
            learning_rate=.09,random_state=79103,early_stopping=False).fit(
                v[:,:,:l].reshape(-1,l),common.ravel()) for l in (3,v.shape[-1])]


def bayes(raw,s):
    # Numerical quadrature for continuous offsets. Integrate out both loads.
    nodes,p=np.polynomial.legendre.leggauss(9)
    p=p/2
    values=np.r_[0,.45*nodes,np.zeros(18)]
    offsets=np.zeros((28,2))
    offsets[1:10,:]=.45*nodes[:,None]
    offsets[10:19,0]=.9*nodes
    offsets[19:,1]=.9*nodes
    prior=np.r_[.25,.45*p,.15*p,.15*p]
    state=fast=prior
    x=inverse(raw)
    result=[]
    for j in range(x.shape[1]):
        likelihood=0.
        for mass,prob in [(40.5,.93),(41.5,.07)]:
            diff=(x[:,j,None,:]-mass-offsets)/s[:,None,None]
            var=(3.5**2+2**2+(.09*FRAC*(mass+offsets[:,1]))**2)/(FRAC*(G+raw[:,j,2,None]))**2
            energy=(diff[:,:,0]/.7)**2+diff[:,:,1]**2/var
            likelihood+=prob*np.exp(-.5*np.minimum(energy,1300))/np.sqrt(var)
        def update(st):
            a=likelihood*st
            return a/a.sum(1,keepdims=True)
        a,b=update(fast),update(state)
        result.append(np.column_stack([a@values,b@values]))
        fast=.5*a+.5*prior
        state=.84*b+.16*prior
    return np.stack(result,axis=1)


def predict(raw,s,models):
    if not np.isin(s,LEVELS).all():
        raise ValueError('unknown noise setting')
    m,d,_=measurements(raw)
    v=features(m,d,s)
    pred=[model.predict(v[:,:,:model.n_features_in_].reshape(-1,model.n_features_in_)).reshape(m.shape) for model in models]
    bias=np.concatenate([np.stack([np.zeros_like(m),v[:,:,6],v[:,:,-1]],axis=-1),
                         bayes(raw,s),np.stack(pred,axis=-1)],axis=-1)
    return (m[:,:,None]-np.clip(bias,-CAP,CAP)-41)/s[:,None,None]
