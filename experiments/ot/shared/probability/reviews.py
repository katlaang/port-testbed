import sys
from pathlib import Path
sys.path.insert(1,str(Path(__file__).resolve().parents[2]/'hetero'/'robust'))
import json
from review import data,fit,score
from plan_v4 import create_plan_v4
from run_ot_shadow import observe
SEEDS=[79320,79321,79322,79323,79420,79421,79422,79423]


def controls(seed,n):
    for i,cfg in enumerate(create_plan_v4(seed,n,"DEV")):
        cfg["cranes"]=[(key,[41.5 if w>41 else 40.5 for w in weights]) for key,weights in cfg["cranes"]]
        _,x,_,rule=observe(cfg,"normal",seed*10000+i)
        yield cfg["configuration_id"],x,rule


if __name__=='__main__':
    train=list(data(78201,360,False))+list(data(78213,360,True))
    model=fit([r[2] for r in train],[r[1]!='normal' for r in train])
    cal=list(controls(79300,3600))
    threshold=max(model.predict_proba([r[1] for r in cal])[:,1])
    records=[]
    for seed in SEEDS:
        rows=list(controls(seed,300))
        for r,p in zip(rows,model.predict_proba([r[1] for r in rows])[:,1]):
            records.append(dict(seed=seed,config=r[0],rule=r[2],score=float(p),threshold=float(threshold),review=bool(r[2] or p>threshold)))
    with open('reviews.json','x') as f:
        json.dump(records,f)
