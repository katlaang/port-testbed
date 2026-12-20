"""OT Stage 6: preregistration-aware simulated campaign runner.

Usage after a frozen protocol/plan/model manifest exists:
 python run_ot_stage6.py --phase test --model frozen/selector_v4.joblib \
   --shard 0 --shards 12 --output results/stage6-test/shard-0.jsonl

Smoke runs MUST use excluded TS6-SMOKE configurations and never test IDs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import joblib

from ot_stage6_arm import POLICIES, run_arm_v6
from ot_stage6_plan import create_plan_v6
from plan import plan_digest
from train_v4 import SelectorV4

HERE = Path(__file__).parent
PORT_BASE = 21000


def git_blob_sha(path: Path) -> str:
    b = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()


def registered(phase: str = "test") -> dict:
    manifest = json.loads((HERE / "protocol_stage6.json").read_text())
    proto = HERE / "PROTOCOL_STAGE6.md"
    if hashlib.sha256(proto.read_bytes()).hexdigest() != (HERE / "PROTOCOL_STAGE6.sha256").read_text().split()[0]:
        raise RuntimeError("Stage 6 protocol SHA-256 mismatch")
    for path, sha in manifest["locked_git_blob_sha1"].items():
        actual = git_blob_sha(HERE / path)
        if actual != sha:
            raise RuntimeError(f"Stage 6 locked file mismatch: {path}, got {actual}")
    if phase != "test":
        raise RuntimeError("Only registered test phase supported; smoke is separate")
    plan = create_plan_v6(manifest["plan_seed"], manifest["configurations"], manifest["prefix"])
    digest = plan_digest(plan)
    if digest != manifest["plan_sha256"]:
        raise RuntimeError(f"Stage 6 plan digest mismatch: {digest}")
    return manifest | {"plan": plan}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--phase", choices=("test",), required=True)
    p.add_argument("--shard", type=int, required=True)
    p.add_argument("--shards", type=int, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    proto = registered(a.phase)
    if not 0 <= a.shard < a.shards or a.shards != proto["shards"]:
        raise SystemExit("Shard configuration does not match registration")
    sha = hashlib.sha256(a.model.read_bytes()).hexdigest()
    if sha != proto["frozen_selector_sha256"]:
        raise SystemExit("Frozen stage 4 selector digest mismatch")
    selector = SelectorV4(joblib.load(a.model))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    prior = [json.loads(line) for line in a.output.read_text().splitlines()
             if line.strip()] if a.output.exists() else []
    done = {(r["configuration_id"], r["repeat"], r["policy"]) for r in prior}
    n = 0
    with a.output.open("a") as f:
        for i, cfg in enumerate(proto["plan"]):
            if i % a.shards != a.shard:
                continue
            for rep in range(proto["repeats"]):
                for pol in proto["policies"]:
                    if (cfg["configuration_id"], rep, pol) in done:
                        continue
                    base_port = PORT_BASE + a.shard * 400 + 10 * (n % 30)
                    n += 1
                    row = run_arm_v6(cfg, pol, rep, base_port,
                                     selector=selector if pol == "learned_selector" else None,
                                     speed=proto["speed"])
                    f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
                    f.flush()
                    print(cfg["configuration_id"], rep, pol,
                          row["verdict_status"], flush=True)


if __name__ == "__main__":
    main()
