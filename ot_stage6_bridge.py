"""Engineering bridge to port-terminal stage 4/5 simulations.

Alerts and proposals currently come from a test harness, NOT a live OT
detector. No full-scope verifier or controller uptime witness is yet present.
The bridge MUST report INDETERMINATE rather than invent missing evidence.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any
from ot_stage6_governance import Approval, Gate, OracleEvidence, Request, independent_verdict


def run_engineering_arm(cfg: dict[str, Any], request: Request, gate: Gate, *,
                        approval: Approval | None, repeat: int, base_port: int,
                        speed: float = 200.0) -> dict[str, Any]:
    decision = gate.decide(request, approval)
    if cfg["incident"] == "false_alarm":
        from arm_v5 import run_arm_v5
        raw = run_arm_v5(cfg, decision.action, repeat, base_port, speed=speed)
    else:
        from arm_v4 import run_arm_v4
        raw = run_arm_v4(cfg, decision.action, repeat, base_port, speed=speed)
    outcome = raw["outcome"]
    lost = (outcome["lost_discharge_m3"] + outcome["lost_delivery_m3"]
            if "lost_discharge_m3" in outcome and "lost_delivery_m3" in outcome else None)
    evidence = OracleEvidence(
        target=request.target, scope_complete=None, observation_fresh=True,
        incident_present=cfg["incident"] != "false_alarm",
        security_contained=outcome.get("contained"),
        process_envelope_ok=outcome.get("envelope_ok"),
        lost_flow_m3=lost, controller_unavailable_s=None,
        spoiled_units=len(outcome["spoiled"]) if "spoiled" in outcome else None)
    verdict = independent_verdict(request, evidence, gate.limits, dispatched_action=decision.action)
    return {"schema": "ot-stage6/engineering-bridge/1", "status": "ENGINEERING_NOT_REGISTERED",
            "configuration_id": cfg["configuration_id"], "repeat": repeat,
            "requested_action": request.action, "dispatched_action": decision.action,
            "decision": asdict(decision), "verifier": asdict(verdict),
            "missing_independent_evidence": ["full_scope_witness", "controller_unavailability_s"],
            "raw_stage4_or_stage5_arm": raw}
