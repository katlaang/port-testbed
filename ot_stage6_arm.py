"""Stage 6 governed closed-loop physical arm, simulated OT only.

All policy inputs come from pre-response network observations. The signed
alert feed is separate from the selector; process truth is read only by a
post-action witness. Simulated approvals are NOT real human authorization.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import collector
from arm import OBSERVE_AFTER_S, REAPPLY_S, T_INCIDENT
from arm_v4 import ActorsV4, oracle_v4
from sim_v4 import SimV4
from rules_v4 import logic_violations, rule_evidence, rule_fallback
from ot_stage6_detection import DetectionIntake
from ot_stage6_observer import observed_finding, sign_sensor_event
from ot_stage6_governance import Approval, Gate, Limits, Request, canonical_bytes, independent_verdict
from ot_stage6_witness import ProcessWitness

POLICIES = ("learned_selector", "evidence_rule", "monitor")
SOURCE = "simulated-ot-observer"
MAX_GAP_S = 60.0


def predicted_impact(cfg: dict, action: str) -> tuple[float, float]:
    """Frozen engineering upper-bound estimates; actual measured separately.

    These estimates are intentionally simple and not learned or calibrated.
    They may prove over-conservative or underestimate disruption.
    """
    if action in ("restart_controller", "isolate_and_restart"):
        return (1.1 * cfg["restart_s"] * (cfg["ship_rate"] + cfg["out_rate"]),
                float(cfg["restart_s"]))
    return (0.0, 0.0)


def simulated_approval(key: Ed25519PrivateKey, req: Request, *, repeat: int) -> Approval:
    """External *fixture* identity only: not evidence of human authorization."""
    p = {"target": req.target, "action": req.action, "evidence_id": req.evidence_id,
         "issued_at_s": req.now_s - 1.0, "expires_at_s": req.now_s + 60.0,
         "nonce": f"{req.target}|{repeat}|{req.action}|{req.now_s}",
         "approver": "simulated-operator-fixture"}
    return Approval("operator-fixture", p, base64.b64encode(key.sign(canonical_bytes(p))).decode())


def run_arm_v6(cfg: dict, policy: str, repeat: int, base_port: int,
               selector=None, speed: float = 200.0,
               fault_injection: str | None = None) -> dict:
    if policy not in POLICIES:
        raise ValueError("Unregistered policy")
    if policy == "learned_selector" and selector is None:
        raise ValueError("Frozen selector required for learned policy")
    if not cfg["configuration_id"].startswith("TS6-"):
        raise ValueError("Only registered Stage 6 test configuration names")
    sim = SimV4(cfg, base_port, speed)
    listener = collector.RawListener(sim.ports["mqtt"])
    actors = ActorsV4(sim)
    target = "simulated-port:" + cfg["configuration_id"]
    limits = Limits(max_lost_flow_m3=1500.0, max_controller_unavailable_s=600.0,
                    max_evidence_age_s=180.0)
    signing_feed, signing_operator = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    raw_public = lambda k: k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    intake = DetectionIntake({SOURCE: raw_public(signing_feed)}, frozenset({target}))
    gate = Gate(frozenset({target}), {"operator-fixture": raw_public(signing_operator)}, limits)
    witness = ProcessWitness(frozenset(cid for cid, _ in cfg["reefers"]),
                             frozenset(cid for cid, _ in cfg.get("cranes", [])),
                             target, MAX_GAP_S)
    t_resp = T_INCIDENT + cfg["response_delay_s"]
    t_end = t_resp + OBSERVE_AFTER_S
    snap, reload_at, acted = {}, None, False
    next_reapply = T_INCIDENT + REAPPLY_S if cfg["persistent"] else float("inf")
    legit_at = cfg.get("legit_change_at")
    incident_present = cfg["incident"] != "false_alarm"
    decision_log, alert_log, req, selected_action = {}, {}, None, "monitor_only"
    try:
        sim.start()
        sim.wait_until(T_INCIDENT - 2)
        with sim.lock:
            base = {"discharged": sim.process.tanks.discharged,
                    "delivered": sim.process.tanks.delivered}
        sim.wait_until(T_INCIDENT)
        if incident_present:
            actors.tamper()
        else:
            actors.log.append({"t": sim.now(), "event": "false_alarm_fixture"})
        while sim.now() < t_end:
            t = sim.now()
            if t >= t_resp:
                witness.observe(sim)
            if not snap.get("A") and t >= t_resp - 60:
                snap["A"] = collector.direct_snapshot(sim, listener)
            if not acted and t >= t_resp:
                snap["B"] = collector.direct_snapshot(sim, listener)
                kind, feat, violations = observed_finding(snap, cfg)
                # Explicitly injected false alert; its ground-truth injection is
                # a test fixture, NOT evidence of a detector false-positive rate.
                origin = "observed_baseline" if kind else "none"
                if cfg["incident"] == "false_alarm" and cfg.get("inject_false_alert", False):
                    kind, origin = "observed_anomaly", "injected_false_alert_fixture"
                admitted = None
                if kind is not None:
                    sensor_alert = sign_sensor_event(signing_feed, config_id=cfg["configuration_id"],
                        repeat=repeat, target=target, pre_action=snap, kind=kind,
                        observed_at_s=t, source_id=SOURCE)
                    if fault_injection == "tampered_sensor_signature":
                        sensor_alert = type(sensor_alert)(sensor_alert.payload, "bad-signature")
                    observation_bytes = json.dumps(snap, sort_keys=True, separators=(\",\", \":\"), default=str).encode()\n                    admitted = intake.admit(sensor_alert, t, observation_bytes)
                    alert_log = {"origin": origin, "kind": kind,
                                 "admission": asdict(admitted),
                                 "source_identity": SOURCE}
                if admitted is None or not admitted.admitted:
                    proposal = "monitor_only"
                elif policy == "learned_selector":
                    proposal = selector.choose(feat) or "monitor_only"
                elif policy == "evidence_rule":
                    proposal = rule_evidence(feat, violations)
                else:
                    proposal = "monitor_only"
                impact, unavailable = predicted_impact(cfg, proposal)
                req = Request(target, proposal, admitted.evidence_id if admitted and admitted.admitted else "",
                              "VERIFIED" if admitted and admitted.admitted else "INDETERMINATE",
                              admitted.observed_at_s if admitted and admitted.admitted else t,
                              t, impact, unavailable,
                              planned_cargo_change=bool(cfg.get("legit_change_at") is not None),
                              evidence_source_registered=bool(admitted and admitted.admitted))
                approval = None
                if (proposal in ("restore_config", "isolate_and_restore",
                                 "restart_controller", "isolate_and_restart") and
                        cfg.get("simulated_operator_approval", True)):
                    approval = simulated_approval(signing_operator, req, repeat=repeat)
                decision = gate.decide(req, approval)
                selected_action = decision.action
                decision_log = {"policy": policy, "proposal": proposal,
                                "decision": asdict(decision),
                                "simulated_fixture_approval_supplied": approval is not None}
                reload_at = actors.act(selected_action)
                acted = True
            if reload_at is not None and t >= reload_at:
                actors.reload_after_restart()
                reload_at = None
            if t >= next_reapply:
                actors.tamper()
                next_reapply += REAPPLY_S
            if legit_at is not None and t >= legit_at:
                actors.legitimate_change()
                legit_at = None
            time.sleep(.002)
        witness.observe(sim)
        out = oracle_v4(sim, T_INCIDENT, base)
        if req is None:
            raise RuntimeError("Stage 6 reached endpoint without decision phase")
        lost = float(out["lost_discharge_m3"] + out["lost_delivery_m3"])
        ev, observed = witness.prepare(
            request=req, final_truth=out["truth"],
            contained=out["contained"], envelope_ok=out["envelope_ok"],
            spoiled_count=len(out["spoiled"]),
            lost_flow_m3=lost, t_final=float(out["truth"]["t"]),
            incident_present=incident_present, action=selected_action)
        verdict = independent_verdict(req, ev, limits, dispatched_action=selected_action)
        return {"schema": "ot-stage6/experimental-arm/1",
                "config_id": cfg["configuration_id"],
                "configuration_id": cfg["configuration_id"], "repeat": repeat,
                "policy": policy, "incident_present": incident_present,
                "incident_class": cfg["incident_class"],
                "dispatched_action": selected_action,
                "detector_alert": alert_log, "governed_action": decision_log,
                "verdict_status": verdict.status,
                "within_budget_resolution": verdict.within_budget_resolution,
                "verdict_reason": verdict.reason,
                "process_witness": observed,
                "outcome": {k: v for k, v in out.items() if k != "truth"},
                "oracle_truth": out["truth"],
                "process_events": actors.log,
                "downloads": sim.download_log,
                "plc_writes": sim.plc.write_log,
                "reefer_commands": sim.gateway.command_log,
                "fault_injection": fault_injection,
                "experimental": True}
    finally:
        for closer in (actors.close, listener.close, sim.stop):
            try:
                closer()
            except Exception:
                pass
        time.sleep(.2)
