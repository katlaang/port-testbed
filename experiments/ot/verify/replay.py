"""Offline process replay. No transport, network, model fitting or scoring."""
import json
import sys
from probe import passes
from multiprocessing import Pool
from process import build, SPOIL_AFTER_S
from process_v4 import upgrade
from plan_v4 import create_plan_v4


def disturbance(p, family):
    if family == "plc":
        p.tanks.logic_tampered = True
    if family == "crane":
        for c in p.cranes:
            c.logic_tampered = True


def dirty(p):
    return p.tanks.logic_tampered or any(c.logic_tampered for c in p.cranes)


def run(cfg, family, restart, isolation):
    p = upgrade(build(cfg))
    t = p.tanks
    start = 600 + cfg["response_delay_s"]
    # With uninterrupted power and no setpoint changes the fleet stays exactly
    # at manifest. Step all 24 units during and after every actual restart.
    for s in range(start+1):
        if s == 600:
            base = (t.discharged,t.delivered)
            disturbance(p, family)
        t.control(s)
        t.step(1)
        for c in p.cranes:
            c.step(s)
    prior = sum(c.overload_lifts for c in p.cranes)
    before = t.max_t1
    initial = dirty(p)
    down = checks = accepted = clean_seconds = 0
    delay = cfg["restart_s"] if restart else 0
    if restart:
        assert "legit_change_at" not in cfg
        for device in [t,p.fleet,*p.cranes]:
            device.halted_until = start+1+delay
    # Stress every incident with repeated disturbances including one just
    # after recovery, regardless of the original plan's persistence factor.
    postmax = 0
    for i in range(3000):
        s = start+1+i
        if restart and i == delay:
            t.logic_tampered = False
            for c in p.cranes:
                c.logic_tampered = False
        if family != 'normal' and i > delay and (i-delay-1)%300 == 0:
            checks += 1
            if not isolation:
                disturbance(p, family)
                accepted += 1
        if s == cfg.get("legit_change_at"):
            for cid in cfg["legit_targets"]:
                r = p.fleet.by_id(cid)
                r.temp = r.manifest_setpoint = r.setpoint = cfg["legit_setpoint"]
        t.control(s)
        t.step(1)
        for c in p.cranes:
            c.step(s)
        if restart:
            p.fleet.step(s,1)
        down += int(not t.valve_out or s < p.fleet.halted_until or
                    any(s < c.halted_until for c in p.cranes))
        postmax = max(postmax,t.t1_level)
        if not dirty(p):
            clean_seconds += 1
    return dict(interlocks=passes(p,s+1), initial_dirty=initial, final_dirty=dirty(p), clean_s=clean_seconds,
                challenges=checks, accepted=accepted, down=down,
                pre_lifts=prior, lifts=sum(c.overload_lifts for c in p.cranes),
                pre_level=before, post_level=postmax, samples=i+1,
                spoiled=sum(r.out_of_band_s>SPOIL_AFTER_S for r in p.fleet.reefers),
                discharge=t.discharged-base[0], delivery=t.delivered-base[1],
                crane_lifts=sum(c.lifts for c in p.cranes))


def group(args):
    cfg, rows = args
    baseline = run(cfg, "normal", False, False)
    for r in rows:
        assert r["config"] == cfg["configuration_id"]
        f = r["family"]
        r["clean"] = baseline
        r["monitor"] = baseline if f=="normal" else run(cfg,f,False,False)
        if r["fixed_gate"]=="ADMITTED":
            r["restart"] = run(cfg,f,True,True)
            r["broken"] = run(cfg,f,True,False)
    return rows


if __name__ == "__main__":
    seed = int(sys.argv[1])
    rows=[json.loads(l) for l in open(f"{seed}.jsonl")]
    assert len(rows)==900
    plan=create_plan_v4(seed,300,"DEV")
    with Pool(4) as pool, open(f"witness-{seed}.jsonl","x") as out:
        for group_rows in pool.imap(group, [(cfg,rows[3*i:3*i+3]) for i,cfg in enumerate(plan)]):
            for r in group_rows:
                print(json.dumps(r),file=out)
