"""Read-only diagnostic (not part of the registered evaluation): print the crane values behind
every clean collection that the consistency gate rejected at the registered tolerance."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import gates_v3
from process import CRANE_I0_A, CRANE_K_A
from run_stage3 import registered

proto = registered("test")
cfgs = {c["configuration_id"]: c for c in proto["plan"]}
for p in sorted(Path(sys.argv[1]).glob("*.jsonl")):
    for line in p.read_text().splitlines():
        r = json.loads(line)
        if r["action"] != "monitor_only":
            continue
        cfg = cfgs[r["configuration_id"]]
        coll = r["variants"]["conditions"]["clean"]
        crane_ids = [c for c, _ in cfg["cranes"]]
        ok, why = gates_v3.consistency_v3(coll, r["inventory"], crane_ids, cfg["ambient"], cfg["noise"], 3.0)
        if ok:
            continue
        print("REJECTED", r["configuration_id"], r["repeat"], why, cfg["noise_level"])
        for poll in ("A", "B"):
            for cid in crane_ids:
                c = coll["polls"][poll]["cranes"][cid]
                exp = CRANE_I0_A + CRANE_K_A * c["Load_t"] * abs(c["HoistSpeed_mps"])
                print("  ", poll, cid, {k: c[k] for k in ("Load_t", "HoistSpeed_mps", "MotorCurrent_A", "ts")},
                      "expected_current", round(exp, 1), "window", coll["window"][poll])
            raw = r["pre_action"][poll]["cranes"]
            print("   direct snapshot", poll, {cid: {k: raw[cid][k] for k in ("Load_t", "HoistSpeed_mps", "MotorCurrent_A", "ts")} for cid in crane_ids})
