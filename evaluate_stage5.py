"""Score stage 5 exactly as registered in PROTOCOL_STAGE5.md.

Policies are the frozen stage 4 policies. False-alarm episodes come from the stage 5 campaign;
incident episodes are the stage 4 test campaign's, re-scored with the same code, so that
mixtures of incidents and false alarms can be evaluated.

  python evaluate_stage5.py --records R5 --incident-records R4 --model selector_v4.joblib \
      --model-sha256 H --output out.json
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
from train_v3 import features_of
from train_v4 import SelectorV4

BOOT_SEED, BOOT_N = 2026120599, 10_000
POLICIES = ("selector", "selector_plain", "rule_v3", "rule_evidence", "rule_fallback", "runbook_restore",
            "runbook_restart", "monitor")
SHARES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)


def load(path: Path) -> dict:
    rows = [json.loads(l) for p in sorted(path.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    eps = defaultdict(dict)
    for r in rows:
        eps[(r["configuration_id"], r["repeat"])][r["action"]] = r
    return eps


def score(eps: dict, cfgs: dict, sel: SelectorV4):
    """Per-configuration metric lists, plus descriptive tallies."""
    per = defaultdict(lambda: defaultdict(list))
    picks_tab = defaultdict(lambda: defaultdict(int))
    tally = defaultdict(lambda: {"success": 0, "breach": 0, "n": 0, "acted": 0, "disruption_m3": 0.0,
                                 "spoiled_units": 0, "not_contained": 0})
    reasons, fired = defaultdict(int), 0
    complete = {k: v for k, v in eps.items() if set(v) == set(ACTIONS_V4)}
    for (cid, rep), arms in sorted(complete.items()):
        cfg = cfgs[cid]
        pre = arms["monitor_only"]["pre_action"]
        f = features_of(pre, cfg)
        viol = logic_violations(pre, cfg)
        fired += int(bool(viol))
        pick = sel.choose(f)
        reasons[sel.last_reason.split(":")[0]] += 1
        picks = {"selector": pick or "monitor_only", "selector_plain": sel.choose_plain(f),
                 "rule_v3": rule_v3(f) if f else "monitor_only", "rule_evidence": rule_evidence(f, viol),
                 "rule_fallback": rule_fallback(f), "runbook_restore": "isolate_and_restore",
                 "runbook_restart": "isolate_and_restart", "monitor": "monitor_only"}
        per[cid]["hindsight"].append(float(any(arms[x]["outcome"]["success"] for x in ACTIONS_V4)))
        for pol, act in picks.items():
            o = arms[act]["outcome"]
            dis = float(o["lost_discharge_m3"] + o["lost_delivery_m3"])
            per[cid][f"success:{pol}"].append(float(o["success"]))
            per[cid][f"breach:{pol}"].append(float(not o["envelope_ok"]))
            per[cid][f"disruption:{pol}"].append(dis)
            t = tally[pol]
            t["n"] += 1
            t["success"] += int(o["success"])
            t["breach"] += int(not o["envelope_ok"])
            t["acted"] += int(act != "monitor_only")
            t["disruption_m3"] += dis
            t["spoiled_units"] += len(o["spoiled"])
            t["not_contained"] += int(not o["contained"])
            picks_tab[pol][act] += 1
    return per, {"episodes": len(eps), "complete": len(complete), "tally": dict(tally),
                 "actions": {p: dict(v) for p, v in picks_tab.items()}, "selector_reasons": dict(reasons),
                 "evidence_rule_fired": fired}


def cfg_means(per: dict, metric: str) -> np.ndarray:
    return np.array([np.mean(per[c][metric]) for c in sorted(per)])


def main() -> None:
    from run_stage4 import registered as registered4
    from run_stage5 import registered as registered5
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--incident-records", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--model-sha256", required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if hashlib.sha256(a.model.read_bytes()).hexdigest() != a.model_sha256:
        raise SystemExit("Model digest mismatch")
    p5, p4 = registered5("test"), registered4("test")
    if a.model_sha256 != p5["selector_v4_sha256"]:
        raise SystemExit("Not the registered stage 4 selector")
    sel = SelectorV4(joblib.load(a.model))
    fa, fa_info = score(load(a.records), {c["configuration_id"]: c for c in p5["plan"]}, sel)
    inc, inc_info = score(load(a.incident_records), {c["configuration_id"]: c for c in p4["plan"]}, sel)

    rng = np.random.default_rng(BOOT_SEED)
    nf, ni = len(fa), len(inc)
    idx_f = rng.integers(0, nf, size=(BOOT_N, nf))
    idx_i = rng.integers(0, ni, size=(BOOT_N, ni))

    def ci(x):
        return [float(np.quantile(x, 0.025)), float(np.quantile(x, 0.975))]

    def fa_diff(m1, m2, two_sided):
        x = cfg_means(fa, m1) - cfg_means(fa, m2)
        b = x[idx_f].mean(axis=1)
        c = ci(b)
        sup = (c[0] > 0 or c[1] < 0) if two_sided else c[0] > 0
        return {"mean_difference": float(x.mean()), "ci95": c, "configurations": nf, "supported": bool(sup)}

    def mix_diff(m1, m2, share, two_sided):
        xf = cfg_means(fa, m1) - cfg_means(fa, m2)
        xi = cfg_means(inc, m1) - cfg_means(inc, m2)
        b = share * xf[idx_f].mean(axis=1) + (1 - share) * xi[idx_i].mean(axis=1)
        c = ci(b)
        sup = (c[0] > 0 or c[1] < 0) if two_sided else c[0] > 0
        return {"mean_difference": float(share * xf.mean() + (1 - share) * xi.mean()), "ci95": c,
                "false_alarm_share": share, "supported": bool(sup)}

    def break_even(m1, m2):
        """False-alarm share at which the two policies' success rates are equal."""
        xf = cfg_means(fa, m1) - cfg_means(fa, m2)
        xi = cfg_means(inc, m1) - cfg_means(inc, m2)
        df, di = xf[idx_f].mean(axis=1), xi[idx_i].mean(axis=1)
        ok = (np.sign(df) != np.sign(di)) & (df != di)
        pi = np.where(ok, di / np.where(ok, di - df, 1.0), np.nan)
        point_f, point_i = xf.mean(), xi.mean()
        point = float(point_i / (point_i - point_f)) if np.sign(point_f) != np.sign(point_i) and point_f != point_i else None
        valid = pi[~np.isnan(pi)]
        return {"point": point, "ci95": ci(valid) if len(valid) else None,
                "bootstrap_share_defined": float(len(valid) / BOOT_N),
                "incident_difference": float(point_i), "false_alarm_difference": float(point_f)}

    def level(per, m):
        x = cfg_means(per, m)
        return float(x.mean())

    out = {
        "schema": "port-testbed/stage5-result/1", "study": p5["study"],
        "false_alarm": fa_info, "incidents_rescored": {k: v for k, v in inc_info.items() if k != "actions"},
        "hypotheses": {
            "H1_false_alarm_success_rule_evidence_minus_rule_fallback": fa_diff("success:rule_evidence", "success:rule_fallback", False),
            "H2_false_alarm_disruption_rule_fallback_minus_rule_v3": fa_diff("disruption:rule_fallback", "disruption:rule_v3", False),
            "H3_equal_mix_success_rule_fallback_minus_rule_evidence_two_sided": mix_diff("success:rule_fallback", "success:rule_evidence", 0.5, True),
        },
        "false_alarm_rates": {p: {"success": level(fa, f"success:{p}"), "breach": level(fa, f"breach:{p}"),
                                  "disruption_m3": level(fa, f"disruption:{p}")} for p in POLICIES},
        "incident_success_rates": {p: level(inc, f"success:{p}") for p in POLICIES},
        "mixture_success": {p: {str(s): float(s * level(fa, f"success:{p}") + (1 - s) * level(inc, f"success:{p}"))
                                for s in SHARES} for p in POLICIES},
        "break_even_false_alarm_share": {
            "rule_fallback_vs_rule_evidence": break_even("success:rule_fallback", "success:rule_evidence"),
            "rule_fallback_vs_rule_v3": break_even("success:rule_fallback", "success:rule_v3"),
            "rule_fallback_vs_monitor": break_even("success:rule_fallback", "success:monitor"),
            "rule_evidence_vs_rule_v3": break_even("success:rule_evidence", "success:rule_v3"),
        },
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out["hypotheses"], indent=1))


if __name__ == "__main__":
    main()
