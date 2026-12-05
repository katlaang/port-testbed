"""Score stage 4 exactly as registered in PROTOCOL_STAGE4.md.

  python evaluate_stage4.py --records R --model selector_v4.joblib --model-sha256 H --output out.json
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
from plan_v4 import INCIDENTS_V4
from rules_v4 import logic_violations, rule_evidence, rule_fallback, rule_v3
from train_v3 import features_of
from train_v4 import SelectorV4

BOOT_SEED, BOOT_N = 2026120499, 10_000
POLICIES = ("selector", "selector_plain", "rule_v3", "rule_evidence", "rule_fallback", "runbook_restore",
            "runbook_restart", "monitor")


def boot(x: np.ndarray) -> list[float]:
    rng = np.random.default_rng(BOOT_SEED)
    m = x[rng.integers(0, len(x), size=(BOOT_N, len(x)))].mean(axis=1)
    return [float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))]


def main() -> None:
    from run_stage4 import registered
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
    sel = SelectorV4(joblib.load(a.model))
    rows = [json.loads(l) for p in sorted(a.records.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    eps = defaultdict(dict)
    for r in rows:
        eps[(r["configuration_id"], r["repeat"])][r["action"]] = r
    complete = {k: v for k, v in eps.items() if set(v) == set(ACTIONS_V4)}

    per = defaultdict(lambda: defaultdict(list))          # configuration -> metric -> values
    table = defaultdict(lambda: defaultdict(lambda: {"success": 0, "breach": 0, "n": 0}))   # incident -> policy
    picks_tab = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))                  # incident -> policy -> action
    reasons = defaultdict(lambda: defaultdict(int))
    violations_seen = defaultdict(lambda: {"episodes": 0, "with_violation": 0})
    ceiling = defaultdict(lambda: {"episodes": 0, "winnable": 0})
    winners = defaultdict(lambda: defaultdict(int))
    for (cid, rep), arms in sorted(complete.items()):
        cfg = cfgs[cid]
        inc = cfg["incident"]
        pre = arms["monitor_only"]["pre_action"]
        f = features_of(pre, cfg)
        viol = logic_violations(pre, cfg)
        pick = sel.choose(f)
        reasons[inc][sel.last_reason.split(":")[0]] += 1
        picks = {"selector": pick or "monitor_only", "selector_plain": sel.choose_plain(f),
                 "rule_v3": rule_v3(f) if f else "monitor_only", "rule_evidence": rule_evidence(f, viol),
                 "rule_fallback": rule_fallback(f),
                 "runbook_restore": "isolate_and_restore", "runbook_restart": "isolate_and_restart",
                 "monitor": "monitor_only"}
        violations_seen[inc]["episodes"] += 1
        violations_seen[inc]["with_violation"] += int(bool(viol))
        won = [x for x in ACTIONS_V4 if arms[x]["outcome"]["success"]]
        ceiling[inc]["episodes"] += 1
        ceiling[inc]["winnable"] += int(bool(won))
        for x in won:
            winners[inc][x] += 1
        per[cid]["hindsight"].append(float(bool(won)))
        for pol, act in picks.items():
            o = arms[act]["outcome"]
            t = table[inc][pol]
            t["n"] += 1
            t["success"] += int(o["success"])
            t["breach"] += int(not o["envelope_ok"])
            picks_tab[inc][pol][act] += 1
            per[cid][f"success:{pol}"].append(float(o["success"]))
            per[cid][f"breach:{pol}"].append(float(not o["envelope_ok"]))

    def ids_of(cls):
        return sorted(c for c in per if cls == "all" or cfgs[c]["incident_class"] == cls)

    def diff(m1, m2, cls, two_sided):
        ids = ids_of(cls)
        x = np.array([np.mean(per[c][m1]) - np.mean(per[c][m2]) for c in ids])
        ci = boot(x)
        sup = (ci[0] > 0 or ci[1] < 0) if two_sided else ci[0] > 0
        return {"mean_difference": float(x.mean()), "ci95": ci, "configurations": len(ids), "supported": bool(sup)}

    def level(m, cls):
        ids = ids_of(cls)
        x = np.array([np.mean(per[c][m]) for c in ids])
        return {"mean": float(x.mean()), "ci95": boot(x), "configurations": len(ids)}

    out = {
        "schema": "port-testbed/stage4-result/1", "study": proto["study"],
        "episodes_total": len(eps), "episodes_complete": len(complete), "configurations": len(per),
        "hypotheses": {
            "H1_logic_success_selector_minus_rule_v3": diff("success:selector", "success:rule_v3", "logic", False),
            "H2_logic_success_rule_fallback_minus_rule_v3": diff("success:rule_fallback", "success:rule_v3", "logic", False),
            "H3_logic_success_selector_minus_rule_fallback_two_sided": diff("success:selector", "success:rule_fallback", "logic", True),
            "H4_configuration_success_rule_v3_minus_selector_two_sided": diff("success:rule_v3", "success:selector", "configuration", True),
            "H5_all_success_rule_fallback_minus_selector_two_sided": diff("success:rule_fallback", "success:selector", "all", True),
        },
        "descriptive_rule_evidence_minus_rule_v3_logic": diff("success:rule_evidence", "success:rule_v3", "logic", True),
        "sensitivity_selector_plain_minus_selector": {cls: diff("success:selector_plain", "success:selector", cls, True)
                                                      for cls in ("logic", "configuration", "all")},
        "success_rates": {cls: {**{p: level(f"success:{p}", cls) for p in POLICIES}, "hindsight": level("hindsight", cls)}
                          for cls in ("logic", "configuration", "all")},
        "by_incident": {i: dict(table[i]) for i in INCIDENTS_V4},
        "policy_actions": {i: {p: dict(v) for p, v in picks_tab[i].items()} for i in INCIDENTS_V4},
        "selector_reasons": {i: dict(reasons[i]) for i in INCIDENTS_V4},
        "logic_violations_seen": {i: violations_seen[i] for i in INCIDENTS_V4},
        "hindsight_ceiling": {i: ceiling[i] for i in INCIDENTS_V4},
        "winning_actions": {i: dict(winners[i]) for i in INCIDENTS_V4},
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out["hypotheses"], indent=1))
    for i in INCIDENTS_V4:
        print(i, json.dumps({p: (v["success"], v["n"]) for p, v in out["by_incident"][i].items()}))


if __name__ == "__main__":
    main()
