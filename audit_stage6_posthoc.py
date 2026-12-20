"""Retrospective Stage 6 mechanism audit. NOT a new or re-scored OT trial.

Reads ONLY immutable published Stage 6 raw JSONL; never changes the official
Stage 6 result or counts repeat arms as independent configurations.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from ot_stage7_flow import SignedFlow

POLICIES = ("learned_selector", "evidence_rule", "monitor")


def _count_by(items, func):
    return dict(sorted(Counter(func(r) for r in items).items()))


def inspect(root: Path) -> dict:
    paths = sorted(root.glob("shard-*.jsonl"))
    if len(paths) != 12:
        raise ValueError(f"Expected 12 frozen Stage 6 shard files, got {len(paths)}")
    records = [json.loads(line)
               for path in paths for line in path.read_text().splitlines()
               if line.strip()]
    keyed = {}
    for r in records:
        key = (r["configuration_id"], r["repeat"], r["policy"])
        if key in keyed:
            raise ValueError(f"Duplicate frozen arm {key}")
        if not r["configuration_id"].startswith("TS6-") or r["policy"] not in POLICIES:
            raise ValueError(f"Unexpected frozen arm {key}")
        keyed[key] = r
    configs = {r["configuration_id"] for r in records}
    expected = {(c, repeat, policy) for c in configs
                for repeat in (0, 1) for policy in POLICIES}
    if len(configs) != 24 or set(keyed) != expected or len(records) != 144:
        raise ValueError("Incomplete frozen Stage 6 cohort")

    paired = [
        (keyed[(c, rep, "evidence_rule")], keyed[(c, rep, "learned_selector")],
         keyed[(c, rep, "monitor")])
        for c in sorted(configs) for rep in (0, 1)
    ]
    true_pairs = [triple for triple in paired if triple[0]["incident_present"]]
    negative_pairs = [triple for triple in paired if not triple[0]["incident_present"]]
    if len(true_pairs) != 40 or len(negative_pairs) != 8:
        raise ValueError("Unexpected incident/negative-control count")
    for e, l, m in paired:
        if not (e["incident_present"] == l["incident_present"] == m["incident_present"]):
            raise ValueError("Paired incident labels differ")

    qualified = []
    for e, _, _ in true_pairs:
        o, w = e["outcome"], e["process_witness"]
        if (e["verdict_status"] == "INDETERMINATE" and
                e["verdict_reason"] == "INCOMPLETE_ORACLE_MEASUREMENTS" and
                o["contained"] is True and o["envelope_ok"] is True and
                w["scope_complete"] is True and w["observation_window_complete"] is True):
            flow = SignedFlow(o["lost_discharge_m3"], o["lost_delivery_m3"])
            qualified.append({
                "configuration_id": e["configuration_id"],
                "repeat": e["repeat"],
                "raw_signed_total_m3": flow.signed_total_m3,
                "nonoffsetting_shortfall_m3": flow.nonoffsetting_shortfall_m3,
                "status": "POSTHOC_SENSITIVITY_CANDIDATE_NOT_VERIFIED",
            })

    def incident_kind(r):
        if r["incident_class"] != "logic":
            return r["incident_class"]
        targets = {d.get("target") for d in r.get("downloads", [])
                   if d.get("tampered") is True}
        if targets == {"plc"}:
            return "plc_logic"
        if targets == {"cranes"}:
            return "crane_logic"
        return "unclassified_logic"

    def actuated(r):
        return r["dispatched_action"] != "monitor_only"

    def count_saved(e, m, key):
        return int(m["outcome"][key] is False and e["outcome"][key] is True)

    restart_retamper = []
    for e, _, _ in true_pairs:
        if e["dispatched_action"] != "restart_controller" or incident_kind(e) != "plc_logic":
            continue
        t_action = next((v["t"] for v in e.get("process_events", [])
                        if v.get("event") == "action"), None)
        accepted_rewrites = [d for d in e.get("downloads", [])
                             if d.get("target") == "plc" and d.get("tampered") is True
                             and d.get("accepted") is True and t_action is not None
                             and d["t"] > t_action]
        restart_retamper.append({
            "configuration_id": e["configuration_id"], "repeat": e["repeat"],
            "action_at_s": t_action, "accepted_tamper_after_action": len(accepted_rewrites),
            "logic_tampered_at_endpoint": e["outcome"]["logic"]["tank_logic_tampered"],
        })

    logged = {
        "schema": "port-testbed/stage6/posthoc-mechanism-audit/1",
        "classification": "EXPLORATORY_REANALYSIS_OF_EXISTING_TRIALS",
        "not_a_new_registration": True,
        "frozen_registration": "PORT-STAGE6-FEASIBILITY-20261220-R2",
        "official_stage6_results_must_remain_unchanged": True,
        "total_arms": len(records),
        "unique_configurations": len(configs),
        "paired_incident_trials": len(true_pairs),
        "paired_negative_control_trials": len(negative_pairs),
        "observed_action_counts": _count_by(records, lambda r:
                                           r["policy"] + "/" + r["dispatched_action"]),
        "true_incident_alerts": {
            p: sum(r["detector_alert"].get("admission", {}).get("admitted") is True
                   for r in records if r["incident_present"] and r["policy"] == p)
            for p in POLICIES
        },
        "evidence_rule_vs_monitor": {
            "additional_security_containments": sum(
                not m["outcome"]["contained"] and e["outcome"]["contained"]
                for e, _, m in true_pairs),
            "physical_safety_breaches_prevented": sum(
                count_saved(e, m, "envelope_ok") for e, _, m in true_pairs),
            "spoiled_cargo_units_avoided": sum(
                len(m["outcome"]["spoiled"]) - len(e["outcome"]["spoiled"])
                for e, _, m in true_pairs),
            "discharge_baseline_deviation_rule_minus_monitor_m3": round(sum(
                m["outcome"]["lost_discharge_m3"] -
                e["outcome"]["lost_discharge_m3"] for e, _, m in true_pairs), 3),
        },
        "logic_breakdown": {
            kind: {
                "incident_arms": sum(incident_kind(e) == kind for e, _, _ in true_pairs),
                "admitted_alerts": sum(incident_kind(e) == kind and
                                       e["detector_alert"].get("admission", {}).get("admitted") is True
                                       for e, _, _ in true_pairs),
                "evidence_rule_contained": sum(incident_kind(e) == kind and e["outcome"]["contained"]
                                                for e, _, _ in true_pairs),
            }
            for kind in ("plc_logic", "crane_logic")
        },
        "accepted_program_retamper_after_ungated_restart": restart_retamper,
        "signed_flow_inconclusive_sensitivity_candidates": qualified,
        "sens_candidate_arms": len(qualified),
        "sens_candidate_independent_configurations":
            len({r["configuration_id"] for r in qualified}),
        "limitations": [
            "Post-hoc findings after seeing Stage 6 test data; not a prospective result.",
            "Frozen Stage 6 VERIFIED outcomes remain zero for all three policies.",
            "A flow surplus is not evidence of zero impact on every other safety or availability metric.",
            "The logger records model's chosen action but not per-action probabilities or rejection reasons.",
            "Signed sensor alerts use simulated identities and do not establish real OT credential security.",
            "Process consequences are from a controlled digital twin, not operational equipment.",
        ],
    }
    return logged


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--records", type=Path,
                   default=Path("results/stage6-raw"))
    p.add_argument("--output", type=Path,
                   default=Path("results/stage7-posthoc-audit.json"))
    a = p.parse_args()
    if str(a.output).endswith("stage6-result.json"):
        raise SystemExit("Refusing to overwrite frozen Stage 6 results")
    result = inspect(a.records)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({
        "total_arms": result["total_arms"],
        "evidence_rule_vs_monitor": result["evidence_rule_vs_monitor"],
        "logic_breakdown": result["logic_breakdown"],
        "sens_candidate_arms": result["sens_candidate_arms"],
    }, indent=2))


if __name__ == "__main__":
    main()
