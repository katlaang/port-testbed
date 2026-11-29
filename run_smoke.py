"""Engineering smoke run: checks the laboratory end to end. Uses seed 999, which is reserved for
smoke runs; its outputs are excluded from every study and are never used for training or tuning.

  python run_smoke.py --configs 2 --output smoke.json
"""
from __future__ import annotations

import argparse
import json

import gates
from arm import ACTIONS, run_arm
from plan import create_plan

SMOKE_SEED = 999


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", type=int, default=2)
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    results = []
    for i, cfg in enumerate(create_plan(SMOKE_SEED, a.configs)):
        for k, action in enumerate(ACTIONS):
            r = run_arm(cfg, action, 0, 20000 + 100 * i + 10 * k, SMOKE_SEED, collect_variants=(action == "monitor_only"))
            row = {"configuration_id": cfg["configuration_id"], "action": action, "outcome": r["outcome"]}
            if r["variants"]:
                row["gates"] = {c: {"syntactic": gates.syntactic(v, r["inventory"]),
                                    "consistency": gates.consistency(v, r["inventory"], cfg["ambient"])}
                                for c, v in r["variants"]["conditions"].items()}
            results.append(row)
            print(json.dumps({k2: row[k2] for k2 in ("configuration_id", "action")} | {"success": r["outcome"]["success"]}), flush=True)
    clean_ok = all(row["gates"]["clean"]["syntactic"][0] for row in results if "gates" in row)
    with open(a.output, "w") as f:
        json.dump({"seed": SMOKE_SEED, "excluded_from_studies": True, "results": results}, f, indent=1, default=str)
    if not clean_ok:
        raise SystemExit("smoke: clean telemetry was rejected by the syntactic gate")


if __name__ == "__main__":
    main()
