import numpy as np
from scipy.special import log_ndtr
from model import FRAC,G,inverse,filter_scores
METHODS=['legacy_weighted','uniform','legacy_bayes','static_rule','sticky','fast','diffusion','static_ml','adaptive']
CUT=np.log(999*.93/.07)
B=np.array([[0.,0.]]+[[v,v] for v in [-.4,-.27,-.135,.135,.27,.4]]+
           [[v,0.] for v in [-.85,-.55,.55]]+[[0.,v] for v in [-.85,-.55,.55]])
# Include symmetric positive high local offsets as well.
B=np.vstack((B,[[.85,0],[0,.85]]))
N=len(B)


def fit():
    rng=np.random.default_rng(79301)
    n,k=12000,45
    t=np.arange(k)[None,:]
    phi=rng.uniform(0,2*np.pi,(n,1))
    period=rng.uniform(15,40,(n,1))
    a=rng.uniform(.24,.44,(n,1))
    sign=rng.choice([-1.,1.],(n,1))
    smooth=a*np.sin(2*np.pi*t/period+phi)
    square=a*np.sign(smooth)
    kind=rng.integers(0,3,(n,1))
    phase=np.floor((t+rng.integers(0,10,(n,1)))/rng.integers(5,13,(n,1)))
    common=np.where(kind==0,smooth,np.where(kind==1,square,np.where(phase%3==0,a*sign,0.)))
    ch=rng.integers(0,2,(n,1))
    local=np.where((kind==2)&(phase%3==2),-sign*rng.uniform(.5,.9,(n,1)),0.)
    b=common[:,:,None]+local[:,:,None]*np.eye(2)[(ch+phase.astype(int))%2]
    z=np.argmin(((b[:,:,None,:]-B)**2).sum(-1),axis=2)
    p=np.bincount(z.ravel(),minlength=N)+10
    c=np.bincount((z[:,:-1]*N+z[:,1:]).ravel(),minlength=N*N).reshape(N,N)+10
    return p/p.sum(),c/c.sum(1)[:,None]


def logdiff(x,y):
    return x+np.log(-np.expm1(np.minimum(y-x,-1e-15)))


def predict(raw,s,params):
    x=inverse(raw)
    var=(3.5**2+2**2+(.09*FRAC*41)**2)/(FRAC*(G+raw[:,:,2]))**2
    m=(x[:,:,0]*var+x[:,:,1]*.49)/(var+.49)
    sd=s[:,None]*np.sqrt(.49*var/(var+.49))
    def ll(center):
        distance=np.abs(m-center)
        return logdiff(log_ndtr((.45-distance)/sd),log_ndtr((-.45-distance)/sd))
    uniform=ll(41.5)-ll(40.5)
    legacy=filter_scores(raw,s)[:,:,-1]
    p,t=params
    prior=np.array([.2]+[.6/6]*6+[.2/8]*8)
    kernel=np.exp(-((B[:,None,:]-B)**2).sum(-1)/(.22**2))
    trans=[.9*np.eye(N)+.1*prior,.6*np.eye(N)+.4*prior,
           .92*kernel/kernel.sum(1)[:,None]+.08*prior,t]
    states=[prior,prior,prior,p]
    out=[]
    for j in range(x.shape[1]):
        ll_pair=[]
        for mass in (40.5,41.5):
            u,v=((x[:,j,None,:]-mass-B)/s[:,None,None]).transpose(2,0,1)
            V=(3.5**2+2**2+(.09*FRAC*(mass+B[:,1]))**2)/(FRAC*(G+raw[:,j,2,None]))**2
            ll_pair.append(-.5*((u/.7)**2+v**2/V+np.log(V)))
        a,b=ll_pair
        ma,mb=a.max(1),b.max(1)
        ea,eb=np.exp(a-ma[:,None]),np.exp(b-mb[:,None])
        def ratio(state):
            return mb-ma+np.log((eb*state).sum(1))-np.log((ea*state).sum(1))
        out.append(np.column_stack([ratio(prior),*[ratio(h) for h in states[:3]],ratio(p),ratio(states[-1])]))
        likelihood=np.logaddexp(a+np.log(.93),b+np.log(.07))
        like=np.exp(likelihood-likelihood.max(1)[:,None])
        for i,h in enumerate(states):
            post=h*like
            states[i]=(post/post.sum(1)[:,None])@trans[i]
    # Native weighted comparison is a binary external hurdle.
    return np.concatenate([np.stack([(m-41)/s[:,None],uniform,legacy],axis=-1),np.stack(out,axis=1)],axis=2)
