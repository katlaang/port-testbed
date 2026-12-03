"""Score the atomic crane I/O confirmation run as registered in PROTOCOL_FIXCHECK.md: gate outcomes
for every stage 3 condition at the registered tolerance and over the tolerance sweep.

  python evaluate_fixcheck.py --records R --output results/fixcheck-result.json
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import faults_v3
import gates_v3

K_REGISTERED = 3.0
K_SWEEP = (1.0, 2.0, 3.0, 4.0, 6.0)


def main() -> None:
    from run_fixcheck import registered
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    proto = registered()
    cfgs = {c["configuration_id"]: c for c in proto["plan"]}
    rows = [json.loads(l) for p in sorted(a.records.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    episodes = {(r["configuration_id"], r["repeat"]) for r in rows if r.get("variants")}
    gate_tab = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    sweep = {g: {str(k): defaultdict(int) for k in K_SWEEP} for g in ("consistency", "control")}
    torn = checked = 0
    for r in rows:
        if not r.get("variants"):
            continue
        cfg = cfgs[r["configuration_id"]]
        crane_ids = [c for c, _ in cfg["cranes"]]
        inv = r["inventory"]
        for poll in ("A", "B"):
            for c in (r["pre_action"][poll].get("cranes") or {}).values():
                if c.get("MotorCurrent_A", 0) == 0 and c.get("HoistSpeed_mps", 0) == 0:
                    continue
                checked += 1
                torn += abs(c["MotorCurrent_A"] - (50 + 20 * c["Load_t"] * abs(c["HoistSpeed_mps"]))) > 100
        for cond in faults_v3.CONDITIONS_V3:
            coll = r["variants"]["conditions"][cond]
            for g, res in (("syntactic", gates_v3.syntactic_v3(coll, inv, crane_ids)),
                           ("consistency", gates_v3.consistency_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], K_REGISTERED)),
                           ("control", gates_v3.control_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], K_REGISTERED))):
                gate_tab[cond][g][res[1].split(":")[0]] += 1
            for k in K_SWEEP:
                sweep["consistency"][str(k)][cond] += int(not gates_v3.consistency_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], k)[0])
                sweep["control"][str(k)][cond] += int(not gates_v3.control_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], k)[0])
    out = {"schema": "port-testbed/fixcheck-result/1", "study": proto["study"], "episodes": len(episodes),
           "expected_episodes": proto["configurations"] * proto["repeats"],
           "direct_snapshot_crane_readings_checked": checked,
           "direct_snapshot_crane_readings_off_model_by_over_100A": torn,
           "gate_outcomes": {c: {g: dict(v) for g, v in d.items()} for c, d in gate_tab.items()},
           "tolerance_sweep_rejections": {g: {k: dict(v) for k, v in s.items()} for g, s in sweep.items()},
           "prediction_clean_consistency_rejections_zero": checked > 0 and gate_tab["clean"]["consistency"].get("ADMITTED", 0) == len(episodes)}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: out[k] for k in ("episodes", "direct_snapshot_crane_readings_checked", "direct_snapshot_crane_readings_off_model_by_over_100A",
                                           "prediction_clean_consistency_rejections_zero")}))
    for c in faults_v3.CONDITIONS_V3:
        print(c, json.dumps(out["gate_outcomes"][c]))


if __name__ == "__main__":
    main()
