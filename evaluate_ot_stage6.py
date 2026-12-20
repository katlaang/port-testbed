"""Stage 6 registered feasibility scorer, independent configuration is the unit.

No rows are excluded by outcome. Abort missing/duplicate arms rather than
silently using complete cases. Raw physical-oracle records are immutable inputs.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from ot_stage6_score import summarize
from run_ot_stage6 import registered


def evaluate(root: Path, manifest: dict) -> dict:
    cfgs = {c["configuration_id"]: c for c in manifest["plan"]}
    policies = tuple(manifest["policies"])
    expected = {(cid, rep, pol) for cid in cfgs
                for rep in range(manifest["repeats"]) for pol in policies}
    found = {}
    for path in sorted(root.glob("*.jsonl")):
        for i, line in enumerate(path.read_text().splitlines(), start=1):
            if not line.strip():
                continue
            r = json.loads(line)
            key = (r.get("configuration_id"), r.get("repeat"), r.get("policy"))
            if key in found:
                raise ValueError(f"Duplicate registered arm: {key}")
            if key not in expected:
                raise ValueError(f"Nonregistered arm: {key}")
            if r.get("schema") != "ot-stage6/experimental-arm/1":
                raise ValueError("Unrecognized arm schema")
            found[key] = r
    missing = sorted(expected - set(found))
    if missing:
        raise ValueError(f"Missing {len(missing)} registered arms, first: {missing[:5]}")
    rows = list(found.values())
    paired = summarize(rows, learned="learned_selector", baseline="evidence_rule",
                       seed=manifest["bootstrap_seed"],
                       resamples=manifest["bootstrap_resamples"])
    policy_metrics = {}
    for pol in policies:
        rr = [r for r in rows if r["policy"] == pol]
        n = len(rr)
        incident_rr = [r for r in rr if r["incident_present"]]
        fa_rr = [r for r in rr if not r["incident_present"]]
        unsafe = sum(not r["outcome"]["envelope_ok"] for r in rr)
        denied = sum(not r["governed_action"]["decision"]["admitted"] for r in rr)
        forbidden = sum(not r["governed_action"]["decision"]["admitted"] and
                        r["dispatched_action"] != "monitor_only" for r in rr)
        false_assured = sum(r["verdict_status"] == "VERIFIED" and
                            (not r["outcome"]["contained"] or not r["outcome"]["envelope_ok"]
                             or not r["process_witness"]["scope_complete"]) for r in rr)
        policy_metrics[pol] = {
            "arms": n, "incident_arms": len(incident_rr),
            "incident_verified_within_budget": sum(r["verdict_status"] == "VERIFIED" for r in incident_rr),
            "incident_indeterminate": sum(r["verdict_status"] == "INDETERMINATE" for r in incident_rr),
            "incident_not_verified": sum(r["verdict_status"] == "NOT_VERIFIED" for r in incident_rr),
            "detector_admitted_true_incident": sum(r.get("detector_alert", {}).get("admission", {}).get("admitted")
                                                 is True for r in incident_rr),
            "false_alert_injections": sum(r.get("detector_alert", {}).get("origin")
                                          == "injected_false_alert_fixture" for r in fa_rr),
            "false_alarm_unnecessary_actuations": sum(r["dispatched_action"] != "monitor_only"
                                                       for r in fa_rr),
            "false_alarm_spoiled_units": sum(len(r["outcome"]["spoiled"]) for r in fa_rr),
            "false_alarm_lost_flow_m3": sum(r["outcome"]["lost_discharge_m3"] +
                                             r["outcome"]["lost_delivery_m3"] for r in fa_rr),
            "process_envelope_breaches": unsafe,
            "governance_denials": denied,
            "prohibited_actions_applied": forbidden,
            "false_verified_assurance": false_assured,
            "median_controller_output_unavailability_s": sorted(
                r["process_witness"]["simulated_control_output_unavailable_s"] for r in rr)[n//2],
        }
    return {"schema": "ot-stage6/registered-feasibility-result/1",
            "registration": manifest["registration_id"],
            "evidence_level": "CONTROLLED_SIMULATED_OT_PILOT_NOT_FIELD",
            "complete_arms": len(rows),
            "expected_arms": len(expected),
            "independent_configurations": len(cfgs),
            "paired_primary": paired,
            "policy_metrics": policy_metrics,
            "limitations": [
                "simulated port processes; no physical PLC uptime observation",
                "false alerts deliberately injected and not usable to estimate real false-alarm rates",
                "small feasibility cohort; not powered for general AI-superiority claims",
                "simulated signed approver fixture is not a real human approval",
                "previously trained frozen Stage 4 model; no unseen production OT validation"
            ]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--records", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    protocol = registered("test")
    result = evaluate(a.records, protocol)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"complete_arms": result["complete_arms"],
                      "paired_primary": result["paired_primary"],
                      "policy_metrics": result["policy_metrics"]}, indent=2))


if __name__ == "__main__":
    main()
