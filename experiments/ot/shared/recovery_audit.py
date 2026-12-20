"""Retrospective equal restart counts and complete ranking curves."""
import start
import sys
import csv
import gzip
import json
import numpy as np
sys.path.insert(0,str(start.ROOT.parent/'verify'))
from verify import assess


def analyze(seed):
    with gzip.open(start.ROOT.parent/'verify'/f'witness-{seed}.jsonl.gz','rt') as f:
        rows=[json.loads(l) for l in f]
    assert len(rows)==900
    choices=[]
    for i,r in enumerate(rows):
        if r['fixed_gate']!='ADMITTED':
            continue
        assert r['family']!='normal'
        delay=r['context'][0]
        outcome=assess(r['restart'],r['clean'],True,delay)
        choices.append(dict(index=i,config=r['config'],family=r['family'],duration=delay,
                            thermal=r['thermal_upper_s'],verified=outcome['verified'],
                            spoiled=outcome['spoiled'],down=outcome['downtime']))
    def pick(key,k):
        return sorted(choices,key=lambda a:(a[key],a['index']))[:k]
    def compare(k,l):
        u=pick('thermal',k)
        v=pick('duration',l)
        vec=np.zeros(900)
        metrics={}
        for name,group,sign in [('thermal',u,1),('duration',v,-1)]:
            for a in group:vec[a['index']]+=sign*a['verified']
            metrics[name]=dict(n=len(group),**{j:sum(a[j] for a in group) for j in ('verified','spoiled','down')})
        paired=vec.reshape(300,3).sum(1)
        draws=np.random.default_rng(412).choice(paired,(10000,300)).sum(1)
        metrics.update(net=int(vec.sum()),wins=int((vec>0).sum()),losses=int((vec<0).sum()),
                       ci=np.percentile(draws,[2.5,97.5]).tolist())
        return metrics
    a=sum(x['thermal']<=900 for x in choices)
    b=sum(x['duration']<470 for x in choices)
    with open(f'recovery-{seed}.csv','w',newline='') as f:
        out=csv.writer(f,lineterminator="\n")
        out.writerow(['k','thermal_verified','duration_verified','thermal_spoiled','duration_spoiled','thermal_down','duration_down'])
        for k in range(len(choices)+1):
            out.writerow([k]+[sum(x[j] for x in pick(m,k)) for j in ('verified','spoiled','down') for m in ('thermal','duration')])
    return dict(original=compare(a,b),at_duration_count=compare(b,b),at_thermal_count=compare(a,a))


if __name__=='__main__':
    print(json.dumps({str(i):analyze(i) for i in (78203,78204,78205)},indent=2))
