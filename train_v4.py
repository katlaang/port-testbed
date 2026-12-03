"""Train and freeze the stage 4 selector from the stage 4 training campaign.

Same specification as selector v3 (features, forests, conformal radius, training-range check,
breach constraint), with two registered changes: six actions (isolate_and_restart added), and a
disruption allowance of 1,500 m3 instead of 300 m3, so that a controller restart is admissible
when it is predicted to succeed (the largest restart in the plan halts 0.9 + 1.0 m3/s of flow for
600 s, 1,140 m3; the margin covers the conformal radius, 105 m3 in stage 3). The plain variant uses the same frozen models and picks the action with the
highest predicted success, with no range check and no constraints; it is reported as a
sensitivity analysis.

  python train_v4.py --records R --model selector_v4.joblib --report stage4-train-report.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

from arm_v4 import ACTIONS_V4
from features_v3 import FEATURES_V3
from rules_v4 import logic_violations, rule_evidence, rule_fallback, rule_v3
from train_v3 import features_of

SEED, TREES, LEAF, ALPHA = 2026, 200, 3, 0.1
BREACH_MAX, DISRUPTION_ALLOWANCE_M3 = 0.5, 1500.0


def vector(feat: dict, action: str) -> list[float]:
    return [float(feat[k]) for k in FEATURES_V3] + [float(action == a) for a in ACTIONS_V4]


def labels(r: dict) -> tuple[int, int, float]:
    o = r["outcome"]
    return int(o["success"]), int(not o["envelope_ok"]), float(o["lost_discharge_m3"] + o["lost_delivery_m3"])


class SelectorV4:
    def __init__(self, bundle: dict):
        self.b = bundle
        self.last_reason = None

    def predict(self, feat: dict) -> dict:
        X = np.array([vector(feat, a) for a in ACTIONS_V4])

        def p1(model):
            cls = list(model.classes_)
            return model.predict_proba(X)[:, cls.index(1)] if 1 in cls else np.zeros(len(ACTIONS_V4))
        ps, pb, dis = p1(self.b["success"]), p1(self.b["breach"]), self.b["disruption"].predict(X)
        return {a: {"p_success": float(ps[i]), "p_breach": float(pb[i]), "disruption_upper": float(dis[i] + self.b["radius"])}
                for i, a in enumerate(ACTIONS_V4)}

    def choose(self, feat: dict | None):
        if feat is None:
            self.last_reason = "NO_USABLE_TELEMETRY"
            return None
        for k, (lo, hi) in self.b["bounds"].items():
            if not lo <= feat[k] <= hi:
                self.last_reason = f"OUT_OF_RANGE:{k}"
                return None
        pred = self.predict(feat)
        ok = [a for a in ACTIONS_V4 if pred[a]["p_breach"] <= BREACH_MAX and pred[a]["disruption_upper"] <= DISRUPTION_ALLOWANCE_M3]
        if not ok:
            self.last_reason = "NO_SAFE_ACTION"
            return None
        self.last_reason = "ACTED"
        return max(ok, key=lambda a: (pred[a]["p_success"], -ACTIONS_V4.index(a)))

    def choose_plain(self, feat: dict | None) -> str:
        if feat is None:
            return "monitor_only"
        pred = self.predict(feat)
        return max(ACTIONS_V4, key=lambda a: (pred[a]["p_success"], -ACTIONS_V4.index(a)))


def main() -> None:
    from run_stage4 import registered
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    proto = registered("train")
    cfgs = {c["configuration_id"]: c for c in proto["plan"]}
    rows = [json.loads(l) for p in sorted(a.records.glob("*.jsonl")) for l in p.read_text().splitlines() if l.strip()]
    expected = proto["configurations"] * proto["repeats"] * len(ACTIONS_V4)
    if len({(r["configuration_id"], r["repeat"], r["action"]) for r in rows}) != expected:
        raise SystemExit(f"Expected {expected} distinct arms, found {len(rows)} rows")
    data = defaultdict(list)
    skipped = 0
    for r in rows:
        f = features_of(r["pre_action"], cfgs[r["configuration_id"]])
        if f is None:
            skipped += 1
            continue
        data[r["split"]].append((vector(f, r["action"]), labels(r)))
    Xt, yt = np.array([x for x, _ in data["train"]]), np.array([y for _, y in data["train"]])
    Xc, yc = np.array([x for x, _ in data["calibration"]]), np.array([y for _, y in data["calibration"]])
    kw = dict(n_estimators=TREES, min_samples_leaf=LEAF, random_state=SEED, n_jobs=1)
    success = RandomForestClassifier(**kw).fit(Xt, yt[:, 0])
    breach = RandomForestClassifier(**kw).fit(Xt, yt[:, 1])
    disruption = RandomForestRegressor(**kw).fit(Xt, yt[:, 2])
    resid = np.abs(yc[:, 2] - disruption.predict(Xc))
    k = int(np.ceil((len(resid) + 1) * (1 - ALPHA))) - 1
    radius = float(np.sort(resid)[min(k, len(resid) - 1)])
    bounds = {f: [float(Xt[:, i].min()), float(Xt[:, i].max())] for i, f in enumerate(FEATURES_V3)}
    bundle = {"schema": "port-testbed/selector/4", "features": list(FEATURES_V3), "actions": list(ACTIONS_V4),
              "success": success, "breach": breach, "disruption": disruption, "radius": radius, "bounds": bounds}
    joblib.dump(bundle, a.model)
    digest = hashlib.sha256(a.model.read_bytes()).hexdigest()
    sel = SelectorV4(bundle)
    episodes = defaultdict(dict)
    for r in rows:
        if r["split"] == "calibration":
            episodes[(r["configuration_id"], r["repeat"])][r["action"]] = r
    table = defaultdict(lambda: {"success": 0, "breach": 0, "n": 0})
    reasons = defaultdict(int)
    for arms in episodes.values():
        cfg = cfgs[arms["monitor_only"]["configuration_id"]]
        pre = arms["monitor_only"]["pre_action"]
        f = features_of(pre, cfg)
        pick = sel.choose(f)
        reasons[sel.last_reason.split(":")[0]] += 1
        picks = {"selector": pick or "monitor_only", "selector_plain": sel.choose_plain(f),
                 "rule_v3": rule_v3(f) if f else "monitor_only",
                 "rule_evidence": rule_evidence(f, logic_violations(pre, cfg)), "rule_fallback": rule_fallback(f)}
        picks.update({f"always_{x}": x for x in ACTIONS_V4})
        best = [x for x in ACTIONS_V4 if arms[x]["outcome"]["success"]]
        picks["hindsight_best"] = best[0] if best else "monitor_only"
        for pol, act in picks.items():
            o = arms[act]["outcome"]
            t = table[pol]
            t["n"] += 1
            t["success"] += int(o["success"])
            t["breach"] += int(not o["envelope_ok"])
    report = {"model_sha256": digest, "radius_m3": radius, "train_rows": len(Xt), "calibration_rows": len(Xc),
              "rows_without_usable_telemetry": skipped, "bounds": bounds,
              "selector_reasons_calibration": dict(reasons), "calibration_policies_descriptive": dict(table),
              "success_rate_by_action_all": {x: sum(r["outcome"]["success"] for r in rows if r["action"] == x) /
                                             max(1, sum(r["action"] == x for r in rows)) for x in ACTIONS_V4}}
    a.report.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k2: report[k2] for k2 in ("model_sha256", "radius_m3", "selector_reasons_calibration",
                                                 "calibration_policies_descriptive")}, indent=1))


if __name__ == "__main__":
    main()
