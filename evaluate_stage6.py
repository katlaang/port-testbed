"""Score stage 6 exactly as registered in PROTOCOL_STAGE6.md.

  python evaluate_stage6.py --records R --model selector_v6.joblib --model-sha256 H --output out.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np

from arm_v4 import ACTIONS_V4
from rules_v4 import logic_violations, rule_evidence, rule_fallback, rule_v3
from train_v6 import SelectorV6, features_v6, rule_action

BOOT_SEED, BOOT_N = 2026121399, 10_000
NONINFERIORITY_M3 = 100.0
POLICIES = ("hybrid", "chosen_rule", "rule_evidence", "rule_fallback", "rule_v3", "selector", "selector_plain",
            "runbook_restore", "runbook_restart", "monitor")
CLASSES = ("all", "incident", "false_alarm", "logic", "configuration")


def main() -> None:
    from run_stage6 import registered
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
    bundle = joblib.load(a.model)
    sel, rule_name, delta = SelectorV6(bundle), bundle["chosen_rule"], bundle["delta"]
    rows = [json.loads(l) for p in sorted(a.records.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    eps = defaultdict(dict)
    for r in rows:
        eps[(r["configuration_id"], r["repeat"])][r["action"]] = r
    complete = {k: v for k, v in eps.items() if set(v) == set(ACTIONS_V4)}

    per = defaultdict(lambda: defaultdict(list))
    tally = defaultdict(lambda: defaultdict(lambda: {"n": 0, "success": 0, "breach": 0, "acted": 0, "disruption_m3": 0.0}))
    actions = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    hybrid_reasons = defaultdict(lambda: defaultdict(int))
    overrides = {"n": 0, "hybrid_success": 0, "rule_success": 0, "by_class": defaultdict(lambda: {"n": 0, "hybrid_success": 0, "rule_success": 0})}
    selector_reasons = defaultdict(lambda: defaultdict(int))
    ceiling = defaultdict(lambda: {"episodes": 0, "winnable": 0})
    for (cid, rep), arms in sorted(complete.items()):
        cfg = cfgs[cid]
        cls = cfg["incident_class"]
        pre = arms["monitor_only"]["pre_action"]
        f = features_v6(pre, cfg)
        rule_act = rule_action(rule_name, f, pre, cfg)
        hyb, why = sel.hybrid(f, rule_act, delta)
        hybrid_reasons[cls][why] += 1
        if why == "OVERRIDE":
            for key in (overrides, overrides["by_class"][cls]):
                key["n"] += 1
                key["hybrid_success"] += int(arms[hyb]["outcome"]["success"])
                key["rule_success"] += int(arms[rule_act]["outcome"]["success"])
        pick = sel.choose(f)
        selector_reasons[cls][sel.last_reason] += 1
        picks = {"hybrid": hyb, "chosen_rule": rule_act,
                 "rule_evidence": rule_evidence(f, logic_violations(pre, cfg)), "rule_fallback": rule_fallback(f),
                 "rule_v3": rule_v3(f) if f else "monitor_only", "selector": pick or "monitor_only",
                 "selector_plain": sel.choose_plain(f), "runbook_restore": "isolate_and_restore",
                 "runbook_restart": "isolate_and_restart", "monitor": "monitor_only"}
        won = any(arms[x]["outcome"]["success"] for x in ACTIONS_V4)
        keys = ["all", cls] + (["incident"] if cls != "false_alarm" else [])
        for c in keys:
            ceiling[c]["episodes"] += 1
            ceiling[c]["winnable"] += int(won)
        per[cid]["hindsight"].append(float(won))
        for pol, act in picks.items():
            o = arms[act]["outcome"]
            dis = float(o["lost_discharge_m3"] + o["lost_delivery_m3"])
            per[cid][f"success:{pol}"].append(float(o["success"]))
            per[cid][f"disruption:{pol}"].append(dis)
            for c in keys:
                t = tally[c][pol]
                t["n"] += 1
                t["success"] += int(o["success"])
                t["breach"] += int(not o["envelope_ok"])
                t["acted"] += int(act != "monitor_only")
                t["disruption_m3"] += dis
            actions[cls][pol][act] += 1

    def ids(cls):
        out = []
        for c in sorted(per):
            k = cfgs[c]["incident_class"]
            if cls == "all" or k == cls or (cls == "incident" and k != "false_alarm"):
                out.append(c)
        return out

    rng = np.random.default_rng(BOOT_SEED)
    all_ids = ids("all")
    idx = rng.integers(0, len(all_ids), size=(BOOT_N, len(all_ids)))

    def diff(m1, m2, two_sided):
        x = np.array([np.mean(per[c][m1]) - np.mean(per[c][m2]) for c in all_ids])
        b = x[idx].mean(axis=1)
        ci = [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))]
        sup = (ci[0] > 0 or ci[1] < 0) if two_sided else ci[0] > 0
        return {"mean_difference": float(x.mean()), "ci95": ci, "configurations": len(all_ids), "supported": bool(sup)}

    h2 = diff("disruption:hybrid", "disruption:chosen_rule", True)
    h2["noninferiority_margin_m3"] = NONINFERIORITY_M3
    h2["supported"] = bool(h2["ci95"][1] < NONINFERIORITY_M3)

    def level(m, cls):
        xs = ids(cls)
        return float(np.mean([np.mean(per[c][m]) for c in xs])) if xs else None

    out = {
        "schema": "port-testbed/stage6-result/1", "study": proto["study"], "model_sha256": a.model_sha256,
        "chosen_rule": rule_name, "delta": delta,
        "episodes_total": len(eps), "episodes_complete": len(complete), "configurations": len(per),
        "hypotheses": {
            "H1_success_hybrid_minus_chosen_rule": diff("success:hybrid", "success:chosen_rule", False),
            "H2_disruption_hybrid_minus_chosen_rule_noninferior": h2,
            "H3_success_plain_selector_minus_chosen_rule_two_sided": diff("success:selector_plain", "success:chosen_rule", True),
            "H4_success_selector_minus_chosen_rule_two_sided": diff("success:selector", "success:chosen_rule", True),
        },
        "success_rates": {cls: {p: level(f"success:{p}", cls) for p in POLICIES} | {"hindsight": level("hindsight", cls)} for cls in CLASSES},
        "tally": {cls: {p: dict(v) for p, v in tally[cls].items()} for cls in CLASSES},
        "hindsight_ceiling": {cls: ceiling[cls] for cls in CLASSES},
        "hybrid_reasons": {c: dict(v) for c, v in hybrid_reasons.items()},
        "overrides": {"n": overrides["n"], "hybrid_success": overrides["hybrid_success"], "rule_success": overrides["rule_success"],
                      "by_class": {c: dict(v) for c, v in overrides["by_class"].items()}},
        "selector_reasons": {c: dict(v) for c, v in selector_reasons.items()},
        "actions": {c: {p: dict(v) for p, v in d.items()} for c, d in actions.items()},
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out["hypotheses"], indent=1))


if __name__ == "__main__":
    main()
