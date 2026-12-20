"""Event-based replay equivalent to the port queue at command ticks."""
import json
import numpy as np
from sklearn.metrics import roc_auc_score
from plan_v4 import create_plan_v4
from fusion import sample,predict,METHODS,LEVELS
from freeze import REGIMES
from reviews import SEEDS


def replay(w,alarms,end,incident):
    # Every item is weighed for 20s. Each lift consumes 120s, rejection 21s.
    now=np.full(w.shape[:2],20)
    held=np.zeros(w.shape,bool)
    moves=held.copy()
    times=np.zeros(w.shape,int)
    for k in range(w.shape[2]):
        active=now<end[:,None]
        if not active.any():
            break
        times[:,:,k]=np.where(active,now,0)
        request=active & ((w[:,:,k]<=41) | (incident & (now>=600)))
        held[:,:,k]=request & alarms[:,:,k]
        moves[:,:,k]=request & ~alarms[:,:,k]
        now+=np.where(moves[:,:,k],120,21)
    if (now<end[:,None]).any():
        raise RuntimeError('queue exhausted')
    return moves,held,times


def evaluate(regime,idx):
    f=np.load('frozen.npz')
    params=tuple(f[k] for k in ('centers','shift','scale','prior'))
    cfg=[c for seed in SEEDS for c in create_plan_v4(seed,300,'DEV')]
    review=json.load(open('reviews.json'))
    assert [(r['seed'],r['config']) for r in review]==[(SEEDS[i//300],c['configuration_id']) for i,c in enumerate(cfg)]
    prior=np.array([r['review'] for r in review])
    w=np.array([[np.where(np.array(a)>41,41.5,40.5) for _,a in c['cranes']] for c in cfg])
    s=np.array([c['noise']['load_t'] for c in cfg])
    end=np.array([3601+c['response_delay_s'] for c in cfg])
    rng=np.random.default_rng(78330+idx)
    sd=np.repeat(s,160)
    x,z=sample(rng,w.ravel(),sd,regime)
    scores,integrity,channel=predict(x,sd,params,regime)
    decision=(scores>f['thresholds'][idx,np.searchsorted(LEVELS,sd)]).reshape(*w.shape,-1)
    np.savez_compressed(regime+'.npz',w=w,s=s,end=end,prior=prior,readings=x,component=z,
                        integrity=integrity,channel=channel,decision=decision)
    base,_,times=replay(w,np.zeros_like(w,bool),end,True)
    unsafe=base & (w>41)
    first=unsafe & (times==np.where(unsafe,times,99999).min(axis=(1,2),keepdims=True))
    count=lambda a:a.sum(axis=(1,2))
    rows=[]
    for i,name in enumerate(METHODS):
        moves,holds,t=replay(w,decision[:,:,:,i],end,True)
        normal,false,_=replay(w,decision[:,:,:,i],end,False)
        metrics=dict(baseline=count(unsafe),remaining=count(moves & (w>41)),
                     matched=count(holds & unsafe),new=count(moves & (w>41) & ~unsafe),
                     early_refusal=count(unsafe & (t>0) & (t<600)),unseen=count(unsafe & (t==0)),affected=count(unsafe)>0,
                     first=(count(first)>0)&(count(first & ~holds)==0),
                     false=count(false),combined=(count(false)>0)|prior,
                     bad_holds=count(holds & (w<=41)),safe=count(moves & (w<=41)),
                     healthy=count(normal))
        for j,c in enumerate(cfg):
            rows.append(dict(seed=SEEDS[j//300],config=c['configuration_id'],method=name,
                             **{k:int(v[j]) for k,v in metrics.items()}))
    with open(regime+'.jsonl','w') as out:
        for r in rows:print(json.dumps(r),file=out)
    # Fixed first 25 loads per crane, observed by every policy.
    mask=(np.arange(len(z))%80)<25
    fault=(z>0)&mask
    result=dict(evaluated=int(mask.sum()),faults=int(fault.sum()),
                false_flags=int(((integrity>=.5)&mask&~fault).sum()))
    if fault.any():
        result.update(auc=roc_auc_score(z[mask]>0,integrity[mask]),
                      detected=int((fault&(integrity>=.5)).sum()),
                      localized=int((fault&(channel==(z-1)%3)).sum()))
    return result


if __name__=='__main__':
    print(json.dumps({r:evaluate(r,i) for i,r in enumerate(REGIMES)},indent=2))
