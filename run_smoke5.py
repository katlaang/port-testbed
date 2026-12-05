"""Stage 5 mechanics check on the excluded smoke seed (999). Not part of any study.

Runs every action for a few smoke configurations of each incident type and prints, per arm, the
oracle's outcome and the logic state at the end, so that the incident and action mechanics can be
checked before registration.

  python run_smoke5.py --shard 0 --shards 5 --output smoke5/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from arm_v4 import ACTIONS_V4
from arm_v5 import run_arm_v5
from plan_v5 import create_plan_v5
from rules_v4 import logic_violations

SMOKE_SEED, N = 999, 5


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    plan = create_plan_v5(SMOKE_SEED, N, "SMK")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with a.output.open("w") as f:
        for i, cfg in enumerate(plan):
            if i % a.shards != a.shard:
                continue
            for action in ACTIONS_V4:
                r = run_arm_v5(cfg, action, 0, 23000 + 400 * a.shard + 10 * (n % 30))
                n += 1
                o = r["outcome"]
                row = {"configuration_id": cfg["configuration_id"], "incident": cfg["incident"],
                       "persistent": cfg["persistent"], "action": action, "success": o["success"],
                       "contained": o["contained"], "envelope_ok": o["envelope_ok"], "logic": o["logic"],
                       "max_t1_m": o["max_t1_m"], "overload_lifts": o["overload_lifts"], "spoiled": len(o["spoiled"]),
                       "disruption_m3": o["lost_discharge_m3"] + o["lost_delivery_m3"],
                       "violations": logic_violations(r["pre_action"], cfg),
                       "downloads": r["downloads"]}
                f.write(json.dumps(row) + "\n")
                f.flush()
                print(json.dumps({k: row[k] for k in ("configuration_id", "incident", "persistent", "action", "success",
                                                      "contained", "envelope_ok", "max_t1_m", "overload_lifts",
                                                      "disruption_m3", "violations")}), flush=True)


if __name__ == "__main__":
    main()
