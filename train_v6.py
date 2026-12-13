"""Train and freeze the stage 6 selector and hybrid policy from the stage 6 training campaign.

Selector v6 is selector v4 with one more input, the number of controller-rule violations visible
in the pre-action telemetry (the evidence the evidence rule uses), trained on a campaign in which
half the alerts are false. The hybrid policy acts by the rule by default and lets the selector
override it only when the selector's best admissible action has a predicted success at least
delta above its prediction for the rule's action. On the calibration configurations, and on
nothing else, the training run chooses (1) the rule, the evidence rule or the fallback rule,
whichever succeeds more often (ties go to the evidence rule), and (2) delta from
{0.0, 0.1, 0.2, 0.3, 0.5, never}, whichever gives the hybrid the most successes with that rule
(ties go to the larger delta). Both choices are frozen with the models.

  python train_v6.py --records R --model selector_v6.joblib --report stage6-train-report.json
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
FEATURES_V6 = FEATURES_V3 + ("logic_violations",)
DELTAS = (0.0, 0.1, 0.2, 0.3, 0.5, "never")


def features_v6(polls: dict, cfg: dict) -> dict | None:
    f = features_of(polls, cfg)
    if f is None:
        return None
    return dict(f, logic_violations=float(len(logic_violations(polls, cfg))))


def vector(feat: dict, action: str) -> list[float]:
    return [float(feat[k]) for k in FEATURES_V6] + [float(action == a) for a in ACTIONS_V4]


def labels(r: dict) -> tuple[int, int, float]:
    o = r["outcome"]
    return int(o["success"]), int(not o["envelope_ok"]), float(o["lost_discharge_m3"] + o["lost_delivery_m3"])


def rule_action(name: str, feat: dict | None, polls: dict, cfg: dict) -> str:
    if name == "rule_evidence":
        return rule_evidence(feat, logic_violations(polls, cfg))
    if name == "rule_fallback":
        return rule_fallback(feat)
    raise ValueError(name)


class SelectorV6:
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

    def in_range(self, feat: dict) -> bool:
        return all(lo <= feat[k] <= hi for k, (lo, hi) in self.b["bounds"].items())

    def admissible(self, pred: dict) -> list[str]:
        return [a for a in ACTIONS_V4 if pred[a]["p_breach"] <= BREACH_MAX and pred[a]["disruption_upper"] <= DISRUPTION_ALLOWANCE_M3]

    def choose(self, feat: dict | None):
        if feat is None:
            self.last_reason = "NO_USABLE_TELEMETRY"
            return None
        if not self.in_range(feat):
            self.last_reason = "OUT_OF_RANGE"
            return None
        pred = self.predict(feat)
        ok = self.admissible(pred)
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

    def hybrid(self, feat: dict | None, rule_act: str, delta) -> tuple[str, str]:
        """(action, reason). The rule's action unless the selector's best admissible action is
        predicted to succeed at least delta more often."""
        if delta == "never" or feat is None:
            return rule_act, "RULE"
        if not self.in_range(feat):
            return rule_act, "RULE_OUT_OF_RANGE"
        pred = self.predict(feat)
        ok = self.admissible(pred)
        if not ok:
            return rule_act, "RULE_NO_SAFE_ACTION"
        best = max(ok, key=lambda a: (pred[a]["p_success"], -ACTIONS_V4.index(a)))
        if best != rule_act and pred[best]["p_success"] - pred[rule_act]["p_success"] >= delta:
            return best, "OVERRIDE"
        return rule_act, "RULE"


def main() -> None:
    from run_stage6 import registered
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
    data, skipped = defaultdict(list), 0
    for r in rows:
        f = features_v6(r["pre_action"], cfgs[r["configuration_id"]])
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
    bounds = {f: [float(Xt[:, i].min()), float(Xt[:, i].max())] for i, f in enumerate(FEATURES_V6)}
    bundle = {"schema": "port-testbed/selector/6", "features": list(FEATURES_V6), "actions": list(ACTIONS_V4),
              "success": success, "breach": breach, "disruption": disruption, "radius": radius, "bounds": bounds}
    sel = SelectorV6(bundle)

    episodes = defaultdict(dict)
    for r in rows:
        if r["split"] == "calibration":
            episodes[(r["configuration_id"], r["repeat"])][r["action"]] = r
    cal = []
    for arms in episodes.values():
        cfg = cfgs[arms["monitor_only"]["configuration_id"]]
        pre = arms["monitor_only"]["pre_action"]
        cal.append((arms, cfg, pre, features_v6(pre, cfg)))

    def succ(act, arms):
        return int(arms[act]["outcome"]["success"])
    rule_scores = {n: sum(succ(rule_action(n, f, pre, cfg), arms) for arms, cfg, pre, f in cal) for n in ("rule_evidence", "rule_fallback")}
    chosen_rule = "rule_evidence" if rule_scores["rule_evidence"] >= rule_scores["rule_fallback"] else "rule_fallback"
    delta_scores = {}
    for d in DELTAS:
        delta_scores[str(d)] = sum(succ(sel.hybrid(f, rule_action(chosen_rule, f, pre, cfg), d)[0], arms) for arms, cfg, pre, f in cal)
    best = max(delta_scores.values())
    ranked = [d for d in DELTAS if delta_scores[str(d)] == best]
    chosen_delta = "never" if "never" in ranked else max(ranked)
    bundle.update({"chosen_rule": chosen_rule, "delta": chosen_delta})
    joblib.dump(bundle, a.model)
    digest = hashlib.sha256(a.model.read_bytes()).hexdigest()
    report = {"model_sha256": digest, "radius_m3": radius, "train_rows": len(Xt), "calibration_rows": len(Xc),
              "rows_without_usable_telemetry": skipped, "bounds": bounds, "calibration_episodes": len(cal),
              "calibration_rule_successes": rule_scores, "chosen_rule": chosen_rule,
              "calibration_hybrid_successes_by_delta": delta_scores, "chosen_delta": chosen_delta,
              "calibration_selector_successes": sum(succ(sel.choose(f) or "monitor_only", arms) for arms, cfg, pre, f in cal),
              "calibration_plain_successes": sum(succ(sel.choose_plain(f), arms) for arms, cfg, pre, f in cal),
              "calibration_hindsight": sum(int(any(arms[x]["outcome"]["success"] for x in ACTIONS_V4)) for arms, cfg, pre, f in cal)}
    a.report.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k2: v for k2, v in report.items() if k2 != "bounds"}, indent=1))


if __name__ == "__main__":
    main()
