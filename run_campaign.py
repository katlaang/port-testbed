"""Stage one campaign: execute every action for every configuration and repeat in one shard,
writing one JSON record per arm. Refuses to run unless the registered protocol matches its
recorded SHA-256.

  python run_campaign.py --shard 0 --shards 6 --output results/raw/shard-0.jsonl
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
    proto = json.loads((HERE / "protocol_stage1.json").read_text())
    text = (HERE / "PROTOCOL_STAGE1.md").read_bytes()
    digest = (HERE / "PROTOCOL_STAGE1.sha256").read_text().split()[0]
    if hashlib.sha256(text).hexdigest() != digest:
        raise SystemExit("PROTOCOL_STAGE1.md does not match its registered SHA-256")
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
        for line in a.output.read_text().splitlines():
            r = json.loads(line)
            done.add((r["configuration_id"], r["repeat"], r["action"]))
    n = 0
    with a.output.open("a") as f:
        for i, cfg in enumerate(proto["plan"]):
            if i % a.shards != a.shard:
                continue
            for rep in range(proto["repeats"]):
                for k, action in enumerate(ACTIONS):
                    if (cfg["configuration_id"], rep, action) in done:
                        continue
                    port = 21000 + 200 * a.shard + 10 * (n % 20)
                    n += 1
                    r = run_arm(cfg, action, rep, port, proto["placement_seed"],
                                collect_variants=False, speed=proto["speed"])
                    r["split"] = "train" if i < proto["train_configurations"] else "calibration"
                    f.write(json.dumps(r, default=str) + "\n")
                    f.flush()
                    print(cfg["configuration_id"], rep, action, r["outcome"]["success"], flush=True)


if __name__ == "__main__":
    main()
