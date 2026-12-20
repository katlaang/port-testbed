"""Post-hoc matched false-episode curve, prior three-sensor drift replication."""
import start,sys,gzip,csv,json
import numpy as np
base=start.ROOT.parent/'fusion'/'repeat'
sys.path.insert(0,str(base))
from fusion import sample,predict,METHODS,LEVELS
from run import replay,SEEDS,create_plan_v4


def evaluate():
    f=np.load(base/'frozen.npz')
    params=tuple(f[k] for k in ('centers','shift','scale','prior'))
    cfg=[c for seed in SEEDS for c in create_plan_v4(seed,300,'DEV')]
    with gzip.open(base/'reviews.json.gz','rt') as stream:
        prior=np.array([r['review'] for r in json.load(stream)])
    w=np.array([[np.where(np.array(a)>41,41.5,40.5) for _,a in c['cranes']] for c in cfg])
    s=np.array([c['noise']['load_t'] for c in cfg])
    end=np.array([3601+c['response_delay_s'] for c in cfg])
    sd=np.repeat(s,160)
    x,_=sample(np.random.default_rng(78431),w.ravel(),sd,'drift')
    scores=predict(x,sd,params,'drift')[0]
    healthy,_,_=replay(w,np.zeros_like(w,bool),end,False)
    with open('drift_curve.csv','w',newline='') as stream:
        out=csv.writer(stream,lineterminator="\n")
        out.writerow(['method','extra_normal_holds_target','combined_false_episodes','worst_block','remaining','cutoff_shift'])
        for method in ['stratified','analytic','learned']:
            j=METHODS.index(method)
            margin=(scores[:,j]-f['thresholds'][1,np.searchsorted(LEVELS,sd),j]).reshape(w.shape)
            # Shift every stratum by the same amount in its native score units.
            mx=np.sort(np.where(healthy,margin,-np.inf).max((1,2)))[::-1]
            for k in range(-1,13):
                shift=0 if k<0 else mx[k]
                m,_,_=replay(w,margin>shift,end,True)
                _,h,_=replay(w,margin>shift,end,False)
                normal=h.any((1,2))
                if k>=0:assert normal.sum()==k
                combined=normal|prior
                n=int((m&(w>41)).sum())
                if k<0:assert n==json.loads((base/'report.json').read_text())['drift'][method]['remaining']
                out.writerow([method,k,combined.sum(),max(combined.reshape(4,300).sum(1)),n,shift])


if __name__=='__main__':
    evaluate()
