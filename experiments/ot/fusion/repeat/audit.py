import json
import numpy as np
from fusion import METHODS
from freeze import REGIMES
from reviews import SEEDS


def audit(name):
    with open(name+'.jsonl') as f:
        rows=[json.loads(l) for l in f]
    assert [(r['method'],r['seed'],r['config']) for r in rows]==[
        (m,s,f'DEV-{i:03d}') for m in METHODS for s in SEEDS for i in range(300)]
    assert all(r['remaining']==r['baseline']-r['matched']-r['early_refusal']-r['unseen']+r['new'] for r in rows)
    def get(k):
        return np.array([r[k] for r in rows]).reshape(len(METHODS),4,300)
    counts={k:get(k).sum(axis=(1,2)) for k in rows[0] if k not in ('seed','config','method')}
    blocks=get('combined').sum(axis=2)
    diff=get('remaining')-get('remaining')[-1]
    rng=np.random.default_rng(78399)
    samples=np.zeros((len(METHODS),10000))
    for block in range(4):
        draw=rng.integers(0,300,(10000,300))
        for i in range(len(METHODS)):
            samples[i]+=diff[i,block,draw].sum(axis=1)
    out={}
    for i,m in enumerate(METHODS):
        d={k:int(v[i]) for k,v in counts.items()}
        d.update(blocks=blocks[i].tolist(),eligible=bool(max(blocks[i])<=2),
                 fewer_with_learned=int(diff[i].sum()),
                 ci95=np.percentile(samples[i],[2.5,97.5]).tolist())
        out[m]=d
    return out

if __name__=='__main__':
    print(json.dumps({r:audit(r) for r in REGIMES},indent=2))
