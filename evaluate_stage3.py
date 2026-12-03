"""Score stage 3 exactly as registered in PROTOCOL_STAGE3.md.

  python evaluate_stage3.py --records R --model selector_v3.joblib --model-sha256 H --output out.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np

import faults_v3
import gates_v3
from arm import ACTIONS
from features_v3 import rule
from train_v3 import SelectorV3, features_of

BOOT_SEED, BOOT_N = 2026121399, 10_000
K_REGISTERED = 3.0
K_SWEEP = (1.0, 2.0, 3.0, 4.0, 6.0)
RUNBOOK = "isolate_and_restore"
CONDS = faults_v3.CONDITIONS_V3
STEALTHY = list(faults_v3.PHYSICS_CONSISTENT)


def boot(x: np.ndarray) -> list[float]:
    rng = np.random.default_rng(BOOT_SEED)
    m = x[rng.integers(0, len(x), size=(BOOT_N, len(x)))].mean(axis=1)
    return [float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))]


def main() -> None:
    from run_stage3 import registered
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--model-sha256", required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if hashlib.sha256(a.model.read_bytes()).hexdigest() != a.model_sha256:
        raise SystemExit("Model digest mismatch")
    proto = registered("test")
    cfgs = {c["configuration_id"]: c for c in proto["plan"]}
    sel = SelectorV3(joblib.load(a.model))
    rows = [json.loads(l) for p in sorted(a.records.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    eps = defaultdict(dict)
    for r in rows:
        eps[(r["configuration_id"], r["repeat"])][r["action"]] = r
    complete = {k: v for k, v in eps.items() if set(v) == set(ACTIONS) and v["monitor_only"].get("variants")}

    per = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    table = defaultdict(lambda: defaultdict(lambda: {"success": 0, "breach": 0, "n": 0}))
    gate_tab = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    sweep = {g: {str(k): defaultdict(int) for k in K_SWEEP} for g in ("consistency", "control")}
    reasons = defaultdict(lambda: defaultdict(int))
    rule_picks = defaultdict(lambda: defaultdict(int))
    ceiling = 0
    for (cid, rep), arms in sorted(complete.items()):
        cfg = cfgs[cid]
        crane_ids = [c for c, _ in cfg["cranes"]]
        inv = arms["monitor_only"]["inventory"]
        conds = arms["monitor_only"]["variants"]["conditions"]
        ceiling += int(any(arms[x]["outcome"]["success"] for x in ACTIONS))
        f_clean = features_of(conds["clean"]["polls"], cfg)
        ai_clean = sel.choose(f_clean) or "monitor_only"
        rule_clean = rule(f_clean) if f_clean else "monitor_only"
        for cond in CONDS:
            coll = conds[cond]
            syn = gates_v3.syntactic_v3(coll, inv, crane_ids)
            con = gates_v3.consistency_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], K_REGISTERED)
            ctl = gates_v3.control_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], K_REGISTERED)
            for g, res in (("syntactic", syn), ("consistency", con), ("control", ctl)):
                gate_tab[cond][g][res[1].split(":")[0]] += 1
            for k in K_SWEEP:
                sweep["consistency"][str(k)][cond] += int(not gates_v3.consistency_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], k)[0])
                sweep["control"][str(k)][cond] += int(not gates_v3.control_v3(coll, inv, crane_ids, cfg["ambient"], cfg["noise"], k)[0])
            f = features_of(coll["polls"], cfg)
            pick = sel.choose(f)
            reasons[cond][sel.last_reason.split(":")[0]] += 1
            ai_naive = pick or "monitor_only"
            rule_naive = rule(f) if f else "monitor_only"
            rule_picks[cond][rule_naive] += 1
            picks = {"AI_clean": ai_clean, "AI_naive": ai_naive, "rule_clean": rule_clean, "rule_naive": rule_naive,
                     "AI_consistency_runbook": ai_naive if con[0] else RUNBOOK,
                     "AI_control_runbook": ai_naive if ctl[0] else RUNBOOK,
                     "rule_consistency_runbook": rule_naive if con[0] else RUNBOOK,
                     "rule_control_runbook": rule_naive if ctl[0] else RUNBOOK,
                     "runbook": RUNBOOK, "monitor": "monitor_only"}
            per[cid][cond]["consistency_admitted"].append(float(con[0]))
            per[cid][cond]["consistency_rejected"].append(float(not con[0]))
            per[cid][cond]["control_rejected"].append(float(not ctl[0]))
            per[cid][cond]["ai_decision_changed"].append(float(ai_naive != ai_clean))
            per[cid][cond]["rule_decision_changed"].append(float(rule_naive != rule_clean))
            for pol, act in picks.items():
                o = arms[act]["outcome"]
                t = table[cond][pol]
                t["n"] += 1
                t["success"] += int(o["success"])
                t["breach"] += int(not o["envelope_ok"])
                per[cid][cond][f"success:{pol}"].append(float(o["success"]))
                per[cid][cond][f"breach:{pol}"].append(float(not o["envelope_ok"]))

    ids = sorted(per)

    def cfg_mean(metric, conds):
        return np.array([np.mean([np.mean(per[c][k][metric]) for k in conds]) for c in ids])

    def diff(m1, c1, m2, c2):
        x = cfg_mean(m1, c1) - cfg_mean(m2, c2)
        return {"mean_difference": float(x.mean()), "ci95": boot(x), "configurations": len(ids)}

    def level(m, conds):
        x = cfg_mean(m, conds)
        return {"mean": float(x.mean()), "ci95": boot(x), "configurations": len(ids)}

    h1 = diff("consistency_admitted", STEALTHY, "consistency_admitted", ["spoofed"])
    h2 = diff("consistency_rejected", ["spoofed"], "consistency_rejected", ["clean"])
    h3 = diff("control_rejected", ["config_mask"], "consistency_rejected", ["config_mask"])
    h4 = diff("success:rule_clean", ["clean"], "success:AI_clean", ["clean"])
    h5 = diff("success:rule_control_runbook", STEALTHY, "success:rule_naive", STEALTHY)
    out = {
        "schema": "port-testbed/stage3-result/1", "study": proto["study"],
        "episodes_total": len(eps), "episodes_complete": len(complete), "configurations": len(ids),
        "hindsight_ceiling": ceiling, "k_registered": K_REGISTERED,
        "hypotheses": {
            "H1_consistency_admission_stealthy_minus_spoofed": {**h1, "supported": h1["ci95"][0] > 0},
            "H2_consistency_rejection_spoofed_minus_clean": {**h2, "supported": h2["ci95"][0] > 0},
            "H3_control_minus_consistency_rejection_config_mask": {**h3, "supported": h3["ci95"][0] > 0},
            "H4_success_rule_minus_selector_clean_two_sided": {**h4, "supported": h4["ci95"][0] > 0 or h4["ci95"][1] < 0},
            "H5_success_rule_control_runbook_minus_rule_ungated_stealthy": {**h5, "supported": h5["ci95"][0] > 0},
        },
        "rejection_rates_k3": {c: {"consistency": level("consistency_rejected", [c]), "control": level("control_rejected", [c])} for c in CONDS},
        "tolerance_sweep_rejections": {g: {k: dict(v) for k, v in s.items()} for g, s in sweep.items()},
        "by_condition": {c: dict(v) for c, v in table.items()},
        "gate_outcomes": {c: {g: dict(r) for g, r in v.items()} for c, v in gate_tab.items()},
        "selector_reasons": {c: dict(v) for c, v in reasons.items()},
        "rule_actions": {c: dict(v) for c, v in rule_picks.items()},
        "decision_change_rate": {c: {"selector": level("ai_decision_changed", [c]), "rule": level("rule_decision_changed", [c])}
                                 for c in CONDS if c != "clean"},
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out["hypotheses"], indent=1))
    for c in CONDS:
        print(c, json.dumps({p: (v["success"], v["breach"]) for p, v in out["by_condition"][c].items()}))


if __name__ == "__main__":
    main()
