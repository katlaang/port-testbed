"""Confirmation run for the atomic crane I/O fix (see PROTOCOL_FIXCHECK.md). Re-runs the monitor-only
arm of every stage 3 test episode (same plan seed, configurations and repeats) with
crane_atomic_io enabled, and collects every stage 3 condition. Refuses to run unless the protocol
and code match their registered digests.

  python run_fixcheck.py --shard 0 --shards 6 --output results/fixcheck/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from arm import run_arm
from plan import plan_digest
from plan_v3 import create_plan_v3

HERE = Path(__file__).parent
LOCKED = ("evaluate_fixcheck.py", "opcua_crane.py", "collector.py", "collector_v3.py", "gates_v3.py", "faults_v3.py",
          "plan_v3.py", "process.py", "arm.py", "sim.py", "modbus_plc.py", "noise.py")


def registered() -> dict:
    proto = json.loads((HERE / "protocol_fixcheck.json").read_text())
    if hashlib.sha256((HERE / "PROTOCOL_FIXCHECK.md").read_bytes()).hexdigest() != (HERE / "PROTOCOL_FIXCHECK.sha256").read_text().split()[0]:
        raise SystemExit("PROTOCOL_FIXCHECK.md does not match its registered SHA-256")
    for name in LOCKED:
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != proto["code_sha256"][name]:
            raise SystemExit(f"{name} changed after registration")
    plan = create_plan_v3(proto["plan_seed"], proto["configurations"], proto["prefix"])
    if plan_digest(plan) != proto["plan_sha256"]:
        raise SystemExit("Plan does not match its registered digest")
    for cfg in plan:
        cfg["crane_atomic_io"] = True
    return proto | {"plan": plan}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    proto = registered()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with a.output.open("w") as f:
        for i, cfg in enumerate(proto["plan"]):
            if i % a.shards != a.shard:
                continue
            for rep in range(proto["repeats"]):
                port = 22000 + 300 * a.shard + 10 * (n % 25)   # below the Linux ephemeral range (32768+)
                n += 1
                r = run_arm(cfg, "monitor_only", rep, port, proto["placement_seed"], collect_variants=True,
                            speed=proto["speed"], fault_set="v3")
                f.write(json.dumps(r, default=str) + "\n")
                f.flush()
                print(cfg["configuration_id"], rep, flush=True)


if __name__ == "__main__":
    main()
