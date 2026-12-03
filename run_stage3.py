"""Stage 3 campaigns. Phase "train": every action for every training configuration, no fault
variants. Phase "test": every action for every test configuration, with stage 3 fault variants
collected in each episode's monitor-only arm. Both refuse to run unless the protocol, the
plans and the stage 3 code match their registered digests.

  python run_stage3.py --phase train --shard 0 --shards 6 --output results/stage3-train/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from arm import ACTIONS, run_arm
from plan import plan_digest
from plan_v3 import create_plan_v3

HERE = Path(__file__).parent
LOCKED = ("evaluate_stage3.py", "gates_v3.py", "faults_v3.py", "features_v3.py", "train_v3.py", "plan_v3.py",
          "collector_v3.py", "opcua_crane.py", "noise.py", "process.py", "arm.py", "sim.py", "modbus_plc.py")


def registered(phase: str) -> dict:
    proto = json.loads((HERE / "protocol_stage3.json").read_text())
    if hashlib.sha256((HERE / "PROTOCOL_STAGE3.md").read_bytes()).hexdigest() != (HERE / "PROTOCOL_STAGE3.sha256").read_text().split()[0]:
        raise SystemExit("PROTOCOL_STAGE3.md does not match its registered SHA-256")
    for name in LOCKED:
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != proto["code_sha256"][name]:
            raise SystemExit(f"{name} changed after registration")
    ph = proto[phase]
    plan = create_plan_v3(ph["plan_seed"], ph["configurations"], ph["prefix"])
    if plan_digest(plan) != ph["plan_sha256"]:
        raise SystemExit("Plan does not match its registered digest")
    return proto | ph | {"plan": plan}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("train", "test"), required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    proto = registered(a.phase)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if a.output.exists():
        done = {(r["configuration_id"], r["repeat"], r["action"]) for r in map(json.loads, a.output.read_text().splitlines())}
    n = 0
    with a.output.open("a") as f:
        for i, cfg in enumerate(proto["plan"]):
            if i % a.shards != a.shard:
                continue
            for rep in range(proto["repeats"]):
                for action in ACTIONS:
                    if (cfg["configuration_id"], rep, action) in done:
                        continue
                    port = 30000 + 300 * a.shard + 10 * (n % 25)
                    n += 1
                    variants = a.phase == "test" and action == "monitor_only"
                    r = run_arm(cfg, action, rep, port, proto["placement_seed"], collect_variants=variants,
                                speed=proto["speed"], fault_set="v3")
                    if a.phase == "train":
                        r["split"] = "train" if i < proto["train_configurations"] else "calibration"
                    f.write(json.dumps(r, default=str) + "\n")
                    f.flush()
                    print(cfg["configuration_id"], rep, action, flush=True)


if __name__ == "__main__":
    main()
