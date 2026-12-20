import start, joblib, gzip
import numpy as np
import json
from reviews import SEEDS
from plan_v4 import create_plan_v4
from challenge import CASES,readings
from shared_model import METHODS,predict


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


def evaluate(regime,idx,rep):
    cut=np.load(start.BASE/'frozen.npz')['cut'][2]
    params=joblib.load('trained.joblib')
    cfg=[c for seed in SEEDS[4*rep:4*rep+4] for c in create_plan_v4(seed,300,'DEV')]
    review=json.load(open('reviews.json'))[1200*rep:1200*(rep+1)]
    assert [(r['seed'],r['config']) for r in review]==[(SEEDS[4*rep+i//300],c['configuration_id']) for i,c in enumerate(cfg)]
    prior=np.array([r['review'] for r in review])
    w=np.array([[np.where(np.array(a)>41,41.5,40.5) for _,a in c['cranes']] for c in cfg])
    s=np.array([c['noise']['load_t'] for c in cfg])
    end=np.array([3601+c['response_delay_s'] for c in cfg])
    x=readings(w.reshape(-1,80),np.repeat(s,2),idx,rep)
    scores=predict(x,np.repeat(s,2),params)
    np.savez_compressed(regime+'.npz',w=w,s=s,end=end,prior=prior,readings=x,scores=scores)
    for multiplier,tag in [(.95,'low'),(1.,'main'),(1.05,'high')]:
        decision=(scores>cut*multiplier).reshape(*w.shape,-1)
        export(regime+'-'+tag,rep,w,decision,end,prior,cfg)


def export(regime,rep,w,decision,end,prior,cfg):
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
            rows.append(dict(seed=SEEDS[4*rep+j//300],config=c['configuration_id'],method=name,
                             **{k:int(v[j]) for k,v in metrics.items()}))
    with gzip.open(regime+'.jsonl.gz','wt') as out:
        for r in rows:print(json.dumps(r),file=out)


if __name__=="__main__":
    for rep in range(2):
        for i,case in enumerate(CASES):
            evaluate(str(rep)+case,i,rep)
