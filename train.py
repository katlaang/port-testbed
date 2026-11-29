"""Train and freeze the recommend-only selector from stage one records, as registered.

Models (scikit-learn random forests, 200 trees, minimum leaf size 3, random_state 2026):
  * success classifier: P(success | features, action)
  * breach classifier: P(safety-envelope breach | features, action)
  * disruption regressor: lost ship discharge plus lost pipeline delivery (m3), with a
    split-conformal radius at alpha = 0.1 computed on the calibration configurations.

Selection for one episode (features from the operator's pre-action collection):
  1. Abstain if any feature lies outside its training range (the operator decides).
  2. Exclude actions with P(breach) > 0.5.
  3. Exclude actions whose predicted disruption plus radius exceeds 300 m3.
  4. Recommend the remaining action with the highest P(success); ties go to the less
     disruptive action in the order of ACTIONS. If none remain, abstain.

  python train.py --records results/raw --model selector.joblib --report stage1-report.json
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

from arm import ACTIONS
from features import FEATURES, extract

SEED, TREES, LEAF, ALPHA = 2026, 200, 3, 0.1
BREACH_MAX, DISRUPTION_ALLOWANCE_M3 = 0.5, 300.0
GOLDEN_HH_M = 13.5


def load(records: Path) -> list[dict]:
    rows = []
    for p in sorted(records.glob("*.jsonl")):
        rows += [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    return rows


def arm_features(r: dict, cfg_lookup: dict) -> dict:
    cfg = cfg_lookup[r["configuration_id"]]
    manifest = dict(cfg["reefers"])
    return extract(r["pre_action"], cfg, GOLDEN_HH_M, manifest)


def vector(feat: dict, action: str) -> list[float]:
    return [float(feat[k]) for k in FEATURES] + [float(action == a) for a in ACTIONS]


def labels(r: dict) -> tuple[int, int, float]:
    o = r["outcome"]
    return int(o["success"]), int(not o["envelope_ok"]), float(o["lost_discharge_m3"] + o["lost_delivery_m3"])


class Selector:
    def __init__(self, bundle: dict):
        self.b = bundle
        self.last_reason = None

    def predict(self, feat: dict) -> dict:
        X = np.array([vector(feat, a) for a in ACTIONS])
        ps = self.b["success"].predict_proba(X)[:, list(self.b["success"].classes_).index(1)] if 1 in self.b["success"].classes_ else np.zeros(len(ACTIONS))
        pb = self.b["breach"].predict_proba(X)[:, list(self.b["breach"].classes_).index(1)] if 1 in self.b["breach"].classes_ else np.zeros(len(ACTIONS))
        dis = self.b["disruption"].predict(X)
        return {a: {"p_success": float(ps[i]), "p_breach": float(pb[i]), "disruption_upper": float(dis[i] + self.b["radius"])}
                for i, a in enumerate(ACTIONS)}

    def choose(self, feat: dict):
        for k, (lo, hi) in self.b["bounds"].items():
            if not lo <= feat[k] <= hi:
                self.last_reason = f"OUT_OF_RANGE:{k}"
                return None
        pred = self.predict(feat)
        ok = [a for a in ACTIONS if pred[a]["p_breach"] <= BREACH_MAX and pred[a]["disruption_upper"] <= DISRUPTION_ALLOWANCE_M3]
        if not ok:
            self.last_reason = "NO_SAFE_ACTION"
            return None
        self.last_reason = "ACTED"
        return max(ok, key=lambda a: (pred[a]["p_success"], -ACTIONS.index(a)))


def main() -> None:
    from run_campaign import registered
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()
    proto = registered()
    cfgs = {c["configuration_id"]: c for c in proto["plan"]}
    rows = load(a.records)
    expected = proto["configurations"] * proto["repeats"] * len(ACTIONS)
    if len({(r["configuration_id"], r["repeat"], r["action"]) for r in rows}) != expected:
        raise SystemExit(f"Expected {expected} distinct arms, found {len(rows)} rows")
    data = defaultdict(list)
    for r in rows:
        data[r["split"]].append((vector(arm_features(r, cfgs), r["action"]), labels(r)))
    Xt = np.array([x for x, _ in data["train"]])
    yt = np.array([y for _, y in data["train"]])
    Xc = np.array([x for x, _ in data["calibration"]])
    yc = np.array([y for _, y in data["calibration"]])
    kw = dict(n_estimators=TREES, min_samples_leaf=LEAF, random_state=SEED, n_jobs=1)
    success = RandomForestClassifier(**kw).fit(Xt, yt[:, 0])
    breach = RandomForestClassifier(**kw).fit(Xt, yt[:, 1])
    disruption = RandomForestRegressor(**kw).fit(Xt, yt[:, 2])
    resid = np.abs(yc[:, 2] - disruption.predict(Xc))
    k = int(np.ceil((len(resid) + 1) * (1 - ALPHA))) - 1
    radius = float(np.sort(resid)[min(k, len(resid) - 1)])
    nf = len(FEATURES)
    bounds = {f: [float(Xt[:, i].min()), float(Xt[:, i].max())] for i, f in enumerate(FEATURES)}
    bundle = {"schema": "port-testbed/selector/1", "features": list(FEATURES), "actions": list(ACTIONS),
              "success": success, "breach": breach, "disruption": disruption, "radius": radius, "bounds": bounds,
              "n_features": nf}
    joblib.dump(bundle, a.model)
    digest = hashlib.sha256(a.model.read_bytes()).hexdigest()

    # Descriptive (not a hypothesis test): policies on the calibration configurations.
    sel = Selector(bundle)
    episodes = defaultdict(dict)
    for r in rows:
        if r["split"] == "calibration":
            episodes[(r["configuration_id"], r["repeat"])][r["action"]] = r
    table = defaultdict(lambda: {"success": 0, "breach": 0, "n": 0})
    reasons = defaultdict(int)
    for arms in episodes.values():
        feat = arm_features(arms["monitor_only"], cfgs)
        pick = sel.choose(feat)
        reasons[sel.last_reason.split(":")[0]] += 1
        picks = {"selector_or_monitor": pick or "monitor_only", "hindsight_best": None}
        picks.update({f"always_{x}": x for x in ACTIONS})
        best = [x for x in ACTIONS if arms[x]["outcome"]["success"]]
        picks["hindsight_best"] = best[0] if best else "monitor_only"
        for pol, act in picks.items():
            o = arms[act]["outcome"]
            t = table[pol]
            t["n"] += 1
            t["success"] += int(o["success"])
            t["breach"] += int(not o["envelope_ok"])
    report = {"model_sha256": digest, "radius_m3": radius, "train_rows": len(Xt), "calibration_rows": len(Xc),
              "bounds": bounds, "selector_reasons_calibration": dict(reasons),
              "calibration_policies_descriptive": dict(table),
              "outcome_rates_by_action_all": {x: sum(r["outcome"]["success"] for r in rows if r["action"] == x) /
                                              max(1, sum(r["action"] == x for r in rows)) for x in ACTIONS}}
    a.report.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k2: report[k2] for k2 in ("model_sha256", "radius_m3", "selector_reasons_calibration",
                                                 "calibration_policies_descriptive")}, indent=1))


if __name__ == "__main__":
    main()
