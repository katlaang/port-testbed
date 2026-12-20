"""Stage 6 selector rejection attribution from exploratory repeat simulations.

This program REUSES the 24 published Stage 6 configurations. It is an
unregistered, post-hoc diagnostic and cannot be used to claim a fresh,
independent detection or response result.

Policy, model and simulator remain unchanged. We record the model's internal
reason and read-only counterfactual predictions; those counterfactual choices
are NEVER executed or scored as experimental outcomes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import joblib

from ot_stage6_arm import run_arm_v6
from ot_stage6_plan import create_plan_v6
from train_v4 import BREACH_MAX, DISRUPTION_ALLOWANCE_M3, SelectorV4

MODEL_SHA256 = "06d9de02aa279b78a0a9d6a819c95e92a2eba2af19ec3df8392e22197f895994"


class AuditSelector:
    def __init__(self, real: SelectorV4):
        self.real = real
        self.records = []

    def choose(self, feat: dict | None):
        choice = self.real.choose(feat)
        reason = self.real.last_reason
        record = {"reason": reason, "selected": choice,
                  "is_exploratory_only": True}
        if feat is None:
            record["feature_status"] = "MISSING"
            record["per_action_predictions"] = {}
            record["eligible_actions"] = []
            record["unconstrained_choice"] = None
        else:
            missing_or_outside = {
                k: {"value": feat.get(k), "trained_bounds": [lo, hi]}
                for k, (lo, hi) in self.real.b["bounds"].items()
                if k not in feat or feat[k] < lo or feat[k] > hi
            }
            record["feature_range_failures"] = missing_or_outside
            predictions = self.real.predict(feat)
            record["per_action_predictions"] = predictions
            record["eligible_actions"] = [
                action for action, v in predictions.items()
                if (v["p_breach"] <= BREACH_MAX and
                    v["disruption_upper"] <= DISRUPTION_ALLOWANCE_M3)
            ]
            record["unconstrained_choice"] = self.real.choose_plain(feat)
        self.records.append(record)
        return choice


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--shard", type=int, required=True)
    p.add_argument("--shards", type=int, default=12)
    p.add_argument("--output", type=Path, required=True)
    a=p.parse_args()
    if a.shards != 12 or not 0 <= a.shard < 12:
        raise ValueError("Exploratory diagnostic is fixed to 12 shards")
    sha=hashlib.sha256(a.model.read_bytes()).hexdigest()
    if sha != MODEL_SHA256:
        raise RuntimeError("Frozen selector model SHA mismatch")
    plan=create_plan_v6()
    selector=AuditSelector(SelectorV4(joblib.load(a.model)))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("w") as f:
        for idx,cfg in enumerate(plan):
            if idx % 12 != a.shard:
                continue
            selector.records.clear()
            result=run_arm_v6(cfg, "learned_selector", repeat=0,
                              base_port=27000 + a.shard*50,
                              selector=selector, speed=200.0)
            if len(selector.records) > 1:
                raise RuntimeError("More than one model proposal record")
            attribution=(selector.records[0] if selector.records else
                         {"reason":"NOT_CALLED_NO_ADMITTED_ALERT",
                          "selected":None, "eligible_actions":[],
                          "per_action_predictions":{},
                          "is_exploratory_only":True})
            audit={
                "study": "EXPLORATORY_REPLAY_NOT_REGISTERED",
                "configuration_id": cfg["configuration_id"],
                "policy": "unchanged_stage4_selector",
                "prior_test_configuration_reused": True,
                "model_sha256": sha,
                "detector_admitted": bool(result["detector_alert"].get("admission", {}).get("admitted")),
                "gate_decision": result["governed_action"]["decision"],
                "dispatched_action": result["dispatched_action"],
                "selector": attribution,
            }
            f.write(json.dumps(audit, sort_keys=True) + "\n")
            f.flush()
            print(cfg["configuration_id"], audit["selector"]["reason"], flush=True)


if __name__=="__main__":
    main()
