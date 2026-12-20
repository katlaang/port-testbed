import start, gzip, json
import numpy as np
from shared_model import METHODS
from challenge import CASES
from reviews import SEEDS


def read(name,rep):
    with gzip.open(name+'.jsonl.gz','rt') as f:
        rows=[json.loads(l) for l in f]
    assert [(r['method'],r['seed'],r['config']) for r in rows]==[
        (m,s,f'DEV-{i:03d}') for m in METHODS for s in SEEDS[rep*4:rep*4+4] for i in range(300)]
    assert all(r['remaining']==r['baseline']-r['matched']-r['early_refusal']-r['unseen']+r['new'] for r in rows)
    return {k:np.array([r[k] for r in rows]).reshape(len(METHODS),4,300)
            for k in rows[0] if k not in ('seed','config','method')}


def audit(rep,tag):
    results={}
    allowed=np.ones(len(METHODS),bool)
    total=0
    for name in CASES:
        fields=read(str(rep)+name+"-"+tag,rep)
        tab={}
        for i,m in enumerate(METHODS):
            blocks=fields['combined'][i].sum(1)
            d={k:int(v[i].sum()) for k,v in fields.items()}
            d['blocks']=blocks.tolist()
            d['eligible']=bool(max(blocks)<=2)
            allowed[i]&=d['eligible']
            tab[m]=d
        total+=fields['remaining']
        results[name]=tab
    rng=np.random.default_rng(79190+rep)
    samples=np.zeros((len(METHODS),10000))
    for block in range(4):
        draw=rng.integers(0,300,(10000,300))
        for i in range(len(METHODS)):
            samples[i]+=total[i,block,draw].sum(1)
    counts=total.sum((1,2))
    out={m:dict(remaining=int(counts[i]),eligible=bool(allowed[i])) for i,m in enumerate(METHODS)}
    results['aggregate']=out
    eligible=np.flatnonzero(allowed[:-2])
    for key,ids in [('best_rule',eligible),('static_AI',[-2])]:
        if not len(ids):
            results[key]=None
            continue
        best=ids[np.argmin(counts[ids])]
        diff=samples[ids].min(0)-samples[-1]
        results[key]=dict(comparator=METHODS[best],fewer_with_adaptive=int(counts[best]-counts[-1]),
                          ci95=np.percentile(diff,[2.5,97.5]).tolist(),
                          both_eligible=bool(allowed[-1] and allowed[best]))
    return results


if __name__=='__main__':
    print(json.dumps({t:[audit(0,t),audit(1,t)] for t in ('main','low','high')},indent=2))
