"""Run deterministic closed-loop simulations with batched causal predictions."""
import json
import random
import sys
from plan_v4 import create_plan_v4
from process_v4 import CraneV4
from prelift import commit,features,train

POLICIES=("none","mean","forest")


def cases(seed,stress):
    for i,cfg in enumerate(create_plan_v4(seed,300,"DEV")):
        for j,(name,weights) in enumerate(cfg["cranes"]):
            rng=random.Random(seed*10000+2*i+j)
            if stress:
                weights=[41.5 if x>41 else 40.5 for x in weights]
            yield i,name,weights,cfg['noise']['load_t'],3601+cfg['response_delay_s'],rng


def simulate(items,incident,policy):
    # Batch only the 4 observed samples per active crane, at forecast time.
    cranes=[CraneV4(name,weights) for _,name,weights,_,_,_ in items]
    trace=[[] for c in cranes]
    reading=[[] for c in cranes]
    scores=[None]*len(items)
    # Pre-draw standard errors indexed by load to pair noisy measurements
    # across schedules. No weight or queue index goes to the model.
    errors=[[[rng.gauss(0,sigma) for _ in range(4)] for _ in weights]
            for _,_,weights,sigma,_,rng in items]
    for t in range(max(x[4] for x in items)):
        batch=[]
        for n,c in enumerate(cranes):
            if t>=items[n][4]:
                continue
            if incident and t==600:
                c.logic_tampered=True
            if t-c.cycle_start==20:
                at,score=scores[n]
                assert at==t-5
                before=c.lifts
                if policy=='none':
                    c.step(t)
                    request,veto=c.lifting,False
                else:
                    request,veto=commit(c,t,score>=.5)
                trace[n].append((c.index, t, c.weights[c.index], round(score,12),
                                 request, veto, c.lifts>before))
                scores[n]=None
                continue
            c.step(t)
            phase=int(t-c.cycle_start)
            if phase in (0,5,10,15):
                if phase==0:
                    reading[n]=[]
                reading[n].append(c.load_t+errors[n][c.index][phase//5])
                if phase==15:
                    batch.append(n)
        if batch:
            X=[features(reading[n]) for n in batch]
            if policy=="forest":
                probs=MODEL.predict_proba(X)[:,1]
            else:
                probs=[float(x[0]>41) for x in X]
            for n,score in zip(batch,probs):
                scores[n]=(t,float(score))
    return [dict(events=ev,lifts=c.lifts,over=c.overload_lifts,rejected=c.rejected)
            for c,ev in zip(cranes,trace)]


def run(seed,stress):
    output=[dict(config=f"DEV-{i:03d}") for i in range(300)]
    for incident in (False,True):
        for policy in POLICIES:
            items=list(cases(seed,stress))
            result=simulate(items,incident,policy)
            for i,row in enumerate(output):
                row[('incident_' if incident else 'normal_')+policy]=result[2*i:2*i+2]
    with open(f"events-{seed}.jsonl","x") as f:
        for row in output:
            print(json.dumps(row,separators=(',',':')),file=f)


if __name__=="__main__":
    MODEL=train()
    seed=int(sys.argv[1])
    run(seed,seed==78208)
