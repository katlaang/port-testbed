"""Outcome audit from the completed logs, independent of model implementation."""
from collections import Counter
import json


def read(path):
    with open(path) as f:
        return [json.loads(line) for line in f]


def events(pair):
    out={}
    assert len(pair)==2
    for crane,log in enumerate(pair):
        previous=-1
        for k,t,w,p,asked,held,moved in log["events"]:
            assert k==previous+1 and held<=asked and moved==(asked and not held)
            assert t==20 if k==0 else t==last+(120 if lifted else 21)
            assert 0<=p<=1
            out[crane,k]=(t,w,p,asked,held,moved)
            previous,last,lifted=k,t,moved
        assert log['lifts']==sum(e[-1] for e in log['events'])
        assert log['over']==sum(e[-1] and e[2]>41 for e in log['events'])
        assert log['rejected']==len(log['events'])-log['lifts']
    return out


def audit(seed):
    rows=read(f"dense-{seed}.jsonl")
    ids=[f'DEV-{i:03d}' for i in range(300)]
    assert [r['config'] for r in rows]==ids
    prior=set()
    if seed!=-1:
        controls=[r for r in read(f"{seed}.jsonl" if seed==78206 else f"controls-{seed}.jsonl") if r["family"]=="normal"]
        assert [r['config'] for r in controls]==ids
        prior={r['config'] for r in controls if r['window_rule'] or r['detector']>.7109744884744885}
    results={}
    for policy in ('ridge','mean','margin'):
        s=Counter()
        for r in rows:
            clean=events(r['normal_none'])
            normal=events(r['normal_'+policy])
            base=events(r['incident_none'])
            guard=events(r['incident_'+policy])
            hazard={k for k,(_,w,_,_,_,m) in base.items() if w>41 and m}
            left={k for k,(_,w,_,_,_,m) in guard.items() if w>41 and m}
            blocked={k for k,(_,w,_,_,h,_) in guard.items() if w>41 and h}
            for k in base.keys() & guard.keys():
                assert base[k][1]==guard[k][1]
            for arm in (normal,guard):
                assert all(h==(p>=.5 and a) for t,w,p,a,h,m in arm.values())
            first=min(hazard,key=lambda k:base[k][0]) if hazard else None
            false=sum(h for t,w,p,a,h,m in normal.values())
            safe=lambda arm:sum(m and w<=41 for t,w,p,a,h,m in arm.values())
            s.update(dict(unsafe_baseline=len(hazard),unsafe_remaining=len(left),
                          matched_prevented=len(hazard & blocked),
                          unmatched=len(hazard-guard.keys()),new_unsafe=len(left-hazard),
                          additional_overloads_held=len(blocked-hazard),
                          affected_episodes=int(bool(hazard)),first_prevented=int(first in blocked),
                          unsafe_episodes=int(bool(left)),normal_holds=false,
                          normal_alert_episodes=int(false>0),
                          normal_forecast_episodes=int(any(v[2]>=.5 for v in normal.values())),
                          false_hold_incident=sum(h and w<=41 for t,w,p,a,h,m in guard.values()),
                          normal_safe_lifts=safe(normal),clean_lifts=safe(clean),
                          incident_safe_lifts=safe(guard),unguarded_safe_lifts=safe(base)))
            if seed!=-1:
                s["combined_false_episodes"]+=int(false or r['config'] in prior) if not false else 1
        results[policy]=dict(s)
    return results

if __name__=='__main__':
    print(json.dumps({k:audit(k) for k in (78206,78209,78210)},indent=2))
