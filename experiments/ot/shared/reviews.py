import start
import json
from review import data,fit,score

SEEDS=[79120,79121,79122,79123,79220,79221,79222,79223]

if __name__=='__main__':
    train=list(data(78201,360,False))+list(data(78213,360,True))
    cal=list(data(78202,200,False))+list(data(78214,200,True))
    model=fit([r[2] for r in train],[r[1]!='normal' for r in train])
    cutoff=score(model,cal)
    records=[]
    for seed in SEEDS:
        controls=[r for r in data(seed,300,True) if r[1]=='normal']
        for r,p in zip(controls,model.predict_proba([r[2] for r in controls])[:,1]):
            records.append(dict(seed=seed,config=r[0],rule=r[3],score=float(p),
                                threshold=cutoff,review=bool(r[3] or p>cutoff)))
    with open('reviews.json','x') as f:
        json.dump(records,f)
