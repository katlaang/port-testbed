"""Stage 4 campaigns. Every action for every configuration of the phase's plan. Refuses to run
unless the protocol, the plans and the stage 4 code match their registered digests.

  python run_stage4.py --phase train --shard 0 --shards 10 --output results/stage4-train/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from arm_v4 import ACTIONS_V4, run_arm_v4
from plan import plan_digest
from plan_v4 import create_plan_v4

HERE = Path(__file__).parent
LOCKED = ("evaluate_stage4.py", "train_v4.py", "rules_v4.py", "plan_v4.py", "arm_v4.py", "sim_v4.py", "process_v4.py",
          "features_v3.py", "train_v3.py", "gates_v3.py", "collector.py", "opcua_crane.py", "noise.py", "process.py",
          "arm.py", "sim.py", "modbus_plc.py", "plan.py", "plan_v3.py")
PORT_BASE = 23000          # below the Linux ephemeral range (32768-60999)


def registered(phase: str) -> dict:
    proto = json.loads((HERE / "protocol_stage4.json").read_text())
    if hashlib.sha256((HERE / "PROTOCOL_STAGE4.md").read_bytes()).hexdigest() != (HERE / "PROTOCOL_STAGE4.sha256").read_text().split()[0]:
        raise SystemExit("PROTOCOL_STAGE4.md does not match its registered SHA-256")
    for name in LOCKED:
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != proto["code_sha256"][name]:
            raise SystemExit(f"{name} changed after registration")
    ph = proto[phase]
    plan = create_plan_v4(ph["plan_seed"], ph["configurations"], ph["prefix"])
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
                for action in ACTIONS_V4:
                    if (cfg["configuration_id"], rep, action) in done:
                        continue
                    port = PORT_BASE + 400 * a.shard + 10 * (n % 30)
                    n += 1
                    r = run_arm_v4(cfg, action, rep, port, speed=proto["speed"])
                    if a.phase == "train":
                        r["split"] = "train" if i < proto["train_configurations"] else "calibration"
                    f.write(json.dumps(r, default=str) + "\n")
                    f.flush()
                    print(cfg["configuration_id"], rep, action, flush=True)


if __name__ == "__main__":
    main()
