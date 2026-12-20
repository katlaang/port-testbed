"""Recompute old reviews for matched healthy controls under changed weights.
The original observer retains its own independent Gaussian noise model."""
import json
import sys
import run_ot_shadow as old
from plan_v4 import create_plan_v4
from contextlib import redirect_stdout


def plan(seed,n,prefix):
    cfgs=create_plan_v4(seed,n,prefix)
    if seed in (78209,78210):
        for cfg in cfgs:
            cfg["cranes"]=[(key,[41.5 if w>41 else 40.5 for w in weights])
                           for key,weights in cfg["cranes"]]
    return cfgs


if __name__=="__main__":
    seed=int(sys.argv[1])
    old.create_plan_v4=plan
    with open(f"controls-{seed}.json","x") as out,redirect_stdout(out):
        rows=old.main(seed)
    with open(f"controls-{seed}.jsonl","x") as out:
        for r in rows:
            if r["family"]=="normal":
                print(json.dumps(r),file=out)
