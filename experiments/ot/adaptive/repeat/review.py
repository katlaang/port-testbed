"""Development retraining and paired review audit. No action control."""
import json
from run_ot_shadow import observe, fit
from plan_v4 import create_plan_v4


def data(seed,n,near):
    for i,cfg in enumerate(create_plan_v4(seed,n,"DEV")):
        if near:
            cfg["cranes"]=[(key,[41.5 if w>41 else 40.5 for w in weights])
                           for key,weights in cfg["cranes"]]
        for fam in ("normal","plc","crane"):
            _,x,_,rule=observe(cfg,fam,seed*10000+i)
            yield cfg["configuration_id"],fam,x,rule


def score(model,cal):
    return float(max(model.predict_proba([x for _,f,x,_ in cal if f=='normal'])[:,1]))


def evaluate():
    base=list(data(78201,360,False))
    expanded=base+list(data(78213,360,True))
    cal=list(data(78202,200,False))
    calplus=cal+list(data(78214,200,True))
    models=[]
    for train,controls in ((base,cal),(expanded,calplus)):
        model=fit([x for _,_,x,_ in train],[f!='normal' for _,f,_,_ in train])
        models.append((model,score(model,controls)))
    out={}
    for seed,near in [(78212,True),(78215,False)]:
        rows=list(data(seed,300,near))
        tally={}
        for name,(model,threshold) in zip(['original','expanded'],models):
            scores=model.predict_proba([r[2] for r in rows])[:,1]
            dataout=[dict(config=r[0],family=r[1],rule=r[3],score=float(p),
                          alert=bool(r[3] or p>threshold)) for r,p in zip(rows,scores)]
            tally[name]=dict(threshold=threshold)
            for family in ['normal','plc','crane']:
                tally[name][family]=sum(r['alert'] for r in dataout if r['family']==family)
                tally[name]['rule_'+family]=sum(r['rule'] for r in dataout if r['family']==family)
            with open(f'{name}-{seed}.jsonl','x') as f:
                for record in dataout:
                    print(json.dumps(record),file=f)
        out[seed]=tally
    print(json.dumps(out,indent=2))


if __name__=='__main__':
    evaluate()
