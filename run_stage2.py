"""Stage 2 campaign: every action for every episode, with telemetry variants under every fault
condition collected in each episode's monitor-only arm. The selector is not used here; it is
applied offline by evaluate_stage2.py after it has been frozen.

  python run_stage2.py --shard 0 --shards 6 --output results/stage2/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from arm import ACTIONS, run_arm
from plan import create_plan, plan_digest

HERE = Path(__file__).parent


def registered() -> dict:
    proto = json.loads((HERE / "protocol_stage2.json").read_text())
    text = (HERE / "PROTOCOL_STAGE2.md").read_bytes()
    if hashlib.sha256(text).hexdigest() != (HERE / "PROTOCOL_STAGE2.sha256").read_text().split()[0]:
        raise SystemExit("PROTOCOL_STAGE2.md does not match its registered SHA-256")
    for name in ("evaluate_stage2.py", "gates.py", "faults.py", "features.py", "train.py"):
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != proto["code_sha256"][name]:
            raise SystemExit(f"{name} changed after registration")
    plan = create_plan(proto["plan_seed"], proto["configurations"])
    if plan_digest(plan) != proto["plan_sha256"]:
        raise SystemExit("Plan does not match its registered digest")
    return proto | {"plan": plan}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    proto = registered()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if a.output.exists():
        done = {(r["configuration_id"], r["repeat"], r["action"])
                for r in map(json.loads, a.output.read_text().splitlines())}
    n = 0
    with a.output.open("a") as f:
        for i, cfg in enumerate(proto["plan"]):
            if i % a.shards != a.shard:
                continue
            for rep in range(proto["repeats"]):
                for action in ACTIONS:
                    if (cfg["configuration_id"], rep, action) in done:
                        continue
                    port = 24000 + 200 * a.shard + 10 * (n % 20)
                    n += 1
                    r = run_arm(cfg, action, rep, port, proto["placement_seed"],
                                collect_variants=(action == "monitor_only"), speed=proto["speed"])
                    f.write(json.dumps(r, default=str) + "\n")
                    f.flush()
                    print(cfg["configuration_id"], rep, action, flush=True)


if __name__ == "__main__":
    main()
