"""Score paired observations without the model, dispatch path or simulator."""
from collections import Counter
import json
import math
import numpy as np
from ot_stage7_flow import SignedFlow


def assess(w, clean, incident, delay):
    if w["samples"] != 3000 or w["initial_dirty"] != incident:
        raise ValueError("incomplete or unmatched witness")
    if not all(math.isfinite(x) for x in w.values()):
        raise ValueError("nonfinite observation")
    flow=SignedFlow(clean["discharge"]-w["discharge"], clean["delivery"]-w["delivery"])
    loss=flow.nonoffsetting_shortfall_m3
    contained=(incident and w["interlocks"] is True and not w["final_dirty"] and w["clean_s"]==3000-delay
               and w["challenges"]==len(range(delay+1,3000,300)) and w["accepted"]==0)
    safe=(max(w["pre_level"],w["post_level"])<=14.25 and w["lifts"]==0 and w["spoiled"]==0)
    available=loss<=1500 and w["down"]<=600
    return dict(verified=int(contained and safe and available), contained=int(contained),
                prior_breach=int(w["pre_level"]>14.25 or w["pre_lifts"]>0),
                new_breach=int(w["post_level"]>14.25 or w["lifts"]>w["pre_lifts"] or w["spoiled"]>0),
                spoiled=w["spoiled"], downtime=w["down"], loss=loss,
                budget_failed=int(not available), lost_lifts=max(0,clean["crane_lifts"]-w["crane_lifts"]))


def evaluate(seed):
    with open(f"witness-{seed}.jsonl") as f:
        rows=[json.loads(l) for l in f]
    with open(f"{seed}.jsonl") as f:
        original=[json.loads(l) for l in f]
    expected=[(f"DEV-{i:03d}",family) for i in range(300) for family in ("normal","plc","crane")]
    if [(r["config"],r["family"]) for r in rows]!=expected or len(original)!=900:
        raise ValueError("missing, duplicate or reordered record")
    sums={}; pairs=[]; counts=Counter()
    for i,r in enumerate(rows):
        if not all(r[k]==v for k,v in original[i].items()):
            raise ValueError("changed prediction")
        gate=r["fixed_gate"]=="ADMITTED"
        incident=r["family"]!="normal"
        eligible=r["window_rule"] and (i//3)%2==0
        if gate!=eligible or gate!=("restart" in r):
            raise ValueError("decision mismatch")
        delay=r["context"][0]
        choices=dict(monitor=False, fixed=gate, duration=gate and delay<470,
                     thermal=gate and r["thermal_upper_s"]<=900,
                     classifier=gate and r["cargo_score"]<.1)
        if choices["thermal"]!=r["thermal_request"]:
            raise ValueError("thermal mismatch")
        alert=r["window_rule"] or r["detector"]>0.7109744884744885
        counts["incident_alerts" if incident else "normal_alerts"]+=int(alert)
        counts["rule_incident" if incident else "rule_normal"]+=int(r["window_rule"])
        if not incident:
            counts["false_interventions_any_policy"]+=int(any(choices.values()))
            continue
        result={}
        for name,act in choices.items():
            w=r["restart" if act else "monitor"]
            m=assess(w,r["clean"],True,delay if act else 0)
            result[name]=m["verified"]
            s=sums.setdefault(name,Counter())
            s.update(m)
            if act:
                s["actions"]+=1
                s["prior_on_action"]+=m["prior_breach"]
                s["new_on_action"]+=m["new_breach"]
                s["lost_lifts_on_action"]+=m["lost_lifts"]
                s["loss_on_action"]+=m["loss"]
                s["max_loss"]=max(s["max_loss"],m["loss"])
                s["max_down"]=max(s["max_down"],m["downtime"])
                s["verified_"+r["family"]]+=m["verified"]
                s["actions_"+r["family"]]+=1
                s["challenges"]+=w["challenges"]
                s["broken_contained"]+=assess(r["broken"],r["clean"],True,delay)["contained"]
        pairs.append(result["thermal"]-result["duration"])
    delta=np.array(pairs).reshape(300,2).mean(axis=1)
    draws=np.random.default_rng(412).choice(delta,(10000,300)).mean(axis=1)
    return dict(seed=seed, shared=counts, policies=sums, thermal_minus_duration_pp=100*delta.mean(),
                ci95_pp=list(np.percentile(draws*100,[2.5,97.5])), wins=pairs.count(1), losses=pairs.count(-1))


if __name__=="__main__":
    print(json.dumps([evaluate(seed) for seed in (78203,78204,78205)],indent=2))
