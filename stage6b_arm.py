"""Stage 6B governed containment arm, simulated OT only.

Differs from the Stage 6 arm in five declared ways, all stated in
PROTOCOL_STAGE6B.md:

1. Admission is granted. Every incident arm receives a properly signed alert, so
   the gate sees verified evidence. This is a capability study: detection of
   controller-logic tampering has no protocol representation in the simulator,
   so it cannot be measured here and is assumed instead.
2. Target identification is granted. The scoped action is told which controller
   was tampered. `isolate_and_restart_misscoped` is the negative control that
   measures what granting it wrongly would cost.
3. The response policy is the action. There is no selector and no evidence rule;
   each policy dispatches one named action, so the actions are compared rather
   than the policies that might choose them.
4. The adversary re-download interval comes from the configuration rather than
   the fixed 300 s constant in `arm.py`, and applies only where the
   configuration is persistent.
5. Whether the planned cargo change completed is read from the gateway command
   log, together with the out-of-band minutes and spoiled units on the
   legitimate targets.

Simulated approvals are fixtures and are not human authorization.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import collector
from arm import OBSERVE_AFTER_S, T_INCIDENT
from arm_v4 import ActorsV4, oracle_v4
from sim_v4 import SimV4
from ot_stage6_detection import DetectionIntake
from ot_stage6_observer import observed_finding, sign_sensor_event
from ot_stage6_governance import (Approval, Limits, Request, canonical_bytes,
                                  independent_verdict)
from ot_stage6_witness import ProcessWitness
from stage6b_governance import Gate6B, POLICIES, SCOPED_ACTIONS
from stage6b_verdict import corrected_verdict

POLICIES_6B = ("monitor_only", "restart_controller", "isolate_and_restore",
               "isolate_and_restart", "isolate_and_restart_scoped",
               "isolate_and_restart_misscoped")
SOURCE = "simulated-ot-observer"
MAX_GAP_S = 60.0
PREFIX = "TS6B-"
PEER = {"plc": "cranes", "cranes": "plc"}


def reapply_schedule(cfg: dict, t_end: float) -> list[float]:
    """Times at which the adversary re-downloads a tampered program.

    Taken from the configuration's own sampled interval, never from `arm.py`'s
    fixed 300 s constant, which this module deliberately does not import. Empty
    for a non-persistent configuration, which is re-tampered no further and so
    cannot test whether blocking the engineering path is necessary.
    """
    if not cfg["persistent"]:
        return []
    step = float(cfg["reapply_s"])
    if not step > 0:
        raise ValueError("reapply_s must be positive")
    times, t = [], T_INCIDENT + step
    while t < t_end:
        times.append(t)
        t += step
    return times


def predicted_impact(cfg: dict, action: str) -> tuple[float, float]:
    """Frozen engineering upper bounds, as Stage 6. A scoped restart halts one
    controller rather than all of them, but the estimate is deliberately left at
    the unscoped bound so that no policy is advantaged at the gate's budget
    check. Measured disruption is reported separately."""
    if action in ("restart_controller", "isolate_and_restart") or action in SCOPED_ACTIONS:
        return (1.1 * cfg["restart_s"] * (cfg["ship_rate"] + cfg["out_rate"]),
                float(cfg["restart_s"]))
    return (0.0, 0.0)


def simulated_approval(key: Ed25519PrivateKey, req: Request, *, repeat: int) -> Approval:
    p = {"target": req.target, "action": req.action, "evidence_id": req.evidence_id,
         "issued_at_s": req.now_s - 1.0, "expires_at_s": req.now_s + 60.0,
         "nonce": f"{req.target}|{repeat}|{req.action}|{req.now_s}",
         "approver": "simulated-operator-fixture"}
    return Approval("operator-fixture", p, base64.b64encode(key.sign(canonical_bytes(p))).decode())


class Actors6B(ActorsV4):
    """Stage 4 actors plus a restart scoped to one controller group."""

    def __init__(self, sim):
        super().__init__(sim)
        self.scope_target: str | None = None

    def restart_scoped(self, restart_s: float, target: str):
        """Halt only the named controller group. The reefer fleet is never halted
        by a scoped restart, which is the collateral H4a exists to remove."""
        if target not in PEER:
            raise ValueError("Scoped restart target must be 'plc' or 'cranes'")
        with self.sim.lock:
            until = self.sim.process.t + restart_s
            if target == "plc":
                self.sim.process.tanks.halted_until = until
            else:
                for c in self.sim.process.cranes:
                    c.halted_until = until
        return until

    def reload_after_restart(self):
        if self.scope_target is None:
            return super().reload_after_restart()
        with self.sim.lock:
            p = self.sim.process
            if self.scope_target == "plc":
                p.tanks.hh_trip, p.tanks.pump_enable = p.golden["hh_trip"], p.golden["pump_enable"]
                p.tanks.logic_tampered = False
            else:
                for c in p.cranes:
                    c.overload_limit_t = p.golden["overload_limit_t"]
                    c.logic_tampered = False
        self.log.append({"t": self.sim.now(), "event": "reload_scoped", "target": self.scope_target})
        return None

    def act(self, action: str):
        if action in SCOPED_ACTIONS:
            tampered = self.sim.cfg["tamper_target"]
            self.scope_target = tampered if action == "isolate_and_restart_scoped" else PEER[tampered]
            self.log.append({"t": self.sim.now(), "event": "action", "action": action,
                             "scope_target": self.scope_target, "tampered_target": tampered})
            self.block()
            return self.restart_scoped(self.sim.cfg["restart_s"], self.scope_target)
        return super().act(action)


def cargo_outcome(sim, cfg: dict) -> dict:
    """Two states only. The arm fires a planned change once and never retries a
    refused one, so 'completed late' cannot occur (PROTOCOL_STAGE6B amendment 2)."""
    targets = cfg.get("legit_targets")
    if not targets:
        return {"scheduled": False, "completed": None, "commands": 0, "accepted": 0,
                "out_of_band_min": None, "spoiled": None}
    wanted = set(targets)
    cmds = [c for c in sim.gateway.command_log
            if c["container_id"] in wanted and c["source"] == "ews"
            and float(c["setpoint"]) == float(cfg["legit_setpoint"])]
    accepted = sum(1 for c in cmds if c["accepted"])
    with sim.lock:
        oob = sum(r.out_of_band_s for r in sim.process.fleet.reefers if r.container_id in wanted)
        spoiled = [r.container_id for r in sim.process.fleet.reefers
                   if r.container_id in wanted and r.out_of_band_s > 900]
    return {"scheduled": True, "completed": bool(cmds) and accepted == len(cmds),
            "commands": len(cmds), "accepted": accepted,
            "out_of_band_min": round(oob / 60.0, 2), "spoiled": spoiled}


def run_arm_6b(cfg: dict, policy: str, governance: str, repeat: int, base_port: int,
               speed: float = 200.0) -> dict:
    if policy not in POLICIES_6B:
        raise ValueError("Unregistered Stage 6B response policy")
    if governance not in POLICIES:
        raise ValueError("Unregistered Stage 6B governance policy")
    if not cfg["configuration_id"].startswith(PREFIX):
        raise ValueError("Only registered Stage 6B configuration names")
    if cfg["incident_class"] != "logic":
        raise ValueError("Stage 6B covers controller-logic incidents only")

    sim = SimV4(cfg, base_port, speed)
    listener = collector.RawListener(sim.ports["mqtt"])
    actors = Actors6B(sim)
    target = "simulated-port:" + cfg["configuration_id"]
    limits = Limits(max_lost_flow_m3=1500.0, max_controller_unavailable_s=600.0,
                    max_evidence_age_s=180.0)
    signing_feed, signing_operator = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    raw_public = lambda k: k.public_key().public_bytes(  # noqa: E731
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    intake = DetectionIntake({SOURCE: raw_public(signing_feed)}, frozenset({target}))
    gate = Gate6B(frozenset({target}), {"operator-fixture": raw_public(signing_operator)},
                  limits, policy=governance)
    witness = ProcessWitness(frozenset(cid for cid, _ in cfg["reefers"]),
                             frozenset(cid for cid, _ in cfg.get("cranes", [])),
                             target, MAX_GAP_S)
    t_resp = T_INCIDENT + cfg["response_delay_s"]
    t_end = t_resp + OBSERVE_AFTER_S
    reapply_s = float(cfg["reapply_s"])
    snap, reload_at, acted = {}, None, False
    pending_tampers = reapply_schedule(cfg, t_end)
    legit_at = cfg.get("legit_change_at")
    decision_log, alert_log, req, selected_action = {}, {}, None, "monitor_only"
    tamper_events = 0
    try:
        sim.start()
        sim.wait_until(T_INCIDENT - 2)
        with sim.lock:
            base = {"discharged": sim.process.tanks.discharged,
                    "delivered": sim.process.tanks.delivered}
        sim.wait_until(T_INCIDENT)
        actors.tamper()
        tamper_events += 1
        while sim.now() < t_end:
            t = sim.now()
            if t >= t_resp:
                witness.observe(sim)
            if not snap.get("A") and t >= t_resp - 60:
                snap["A"] = collector.direct_snapshot(sim, listener)
            if not acted and t >= t_resp:
                snap["B"] = collector.direct_snapshot(sim, listener)
                kind, _feat, _violations = observed_finding(snap, cfg)
                origin = "observed_baseline" if kind else "granted_admission_stage6b"
                if kind is None:
                    # Granted admission. Declared in the protocol; the signature
                    # and the intake check are real, only the finding is granted.
                    kind = "observed_anomaly"
                sensor_alert = sign_sensor_event(
                    signing_feed, config_id=cfg["configuration_id"], repeat=repeat,
                    target=target, pre_action=snap, kind=kind, observed_at_s=t, source_id=SOURCE)
                observation_bytes = json.dumps(snap, sort_keys=True, separators=(",", ":"),
                                               default=str).encode()
                admitted = intake.admit(sensor_alert, t, observation_bytes)
                alert_log = {"origin": origin, "kind": kind, "admission": asdict(admitted),
                             "source_identity": SOURCE}
                proposal = policy
                impact, unavailable = predicted_impact(cfg, proposal)
                req = Request(target, proposal,
                              admitted.evidence_id if admitted.admitted else "",
                              "VERIFIED" if admitted.admitted else "INDETERMINATE",
                              admitted.observed_at_s if admitted.admitted else t,
                              t, impact, unavailable,
                              planned_cargo_change=bool(cfg.get("legit_change_at") is not None),
                              evidence_source_registered=bool(admitted.admitted))
                approval = None
                if proposal != "monitor_only" and cfg.get("simulated_operator_approval", True):
                    approval = simulated_approval(signing_operator, req, repeat=repeat)
                decision = gate.decide(req, approval)
                selected_action = decision.action
                decision_log = {"response_policy": policy, "governance_policy": governance,
                                "proposal": proposal, "decision": asdict(decision),
                                "overrides_applied": list(gate.overrides_applied),
                                "simulated_fixture_approval_supplied": approval is not None}
                reload_at = actors.act(selected_action)
                acted = True
            if reload_at is not None and t >= reload_at:
                actors.reload_after_restart()
                reload_at = None
            while pending_tampers and t >= pending_tampers[0]:
                pending_tampers.pop(0)
                actors.tamper()
                tamper_events += 1
            if legit_at is not None and t >= legit_at:
                actors.legitimate_change()
                legit_at = None
            time.sleep(.002)
        witness.observe(sim)
        out = oracle_v4(sim, T_INCIDENT, base)
        if req is None:
            raise RuntimeError("Stage 6B reached endpoint without a decision phase")
        lost = float(out["lost_discharge_m3"] + out["lost_delivery_m3"])
        ev, observed = witness.prepare(
            request=req, final_truth=out["truth"], contained=out["contained"],
            envelope_ok=out["envelope_ok"], spoiled_count=len(out["spoiled"]),
            lost_flow_m3=lost, t_final=float(out["truth"]["t"]),
            incident_present=True, action=selected_action)
        # Both verdicts are recorded. The Stage 6 one carries the issue #11 sign
        # defect, which abstains on a flow surplus; the Stage 6B one corrects it.
        # Neither is used by the primary endpoint, which the evaluator scores
        # from the oracle's contained and envelope_ok under witness scope.
        verdict = independent_verdict(req, ev, limits, dispatched_action=selected_action)
        verdict_6b = corrected_verdict(req, ev, limits, dispatched_action=selected_action)
        return {"schema": "stage6b/containment-arm/1",
                "config_id": cfg["configuration_id"],
                "configuration_id": cfg["configuration_id"], "repeat": repeat,
                "response_policy": policy, "governance_policy": governance,
                "policy": policy, "incident_present": True,
                "incident_class": cfg["incident_class"],
                "tamper_target": cfg["tamper_target"],
                "scope_target": actors.scope_target,
                "persistent": bool(cfg["persistent"]),
                "reapply_s": reapply_s, "tamper_events": tamper_events,
                "cargo_level": cfg["cargo_level"],
                "cargo": cargo_outcome(sim, cfg),
                "dispatched_action": selected_action,
                "detector_alert": alert_log, "governed_action": decision_log,
                "verdict_status": verdict.status,
                "within_budget_resolution": verdict.within_budget_resolution,
                "verdict_reason": verdict.reason,
                "stage6b_verdict_status": verdict_6b.status,
                "stage6b_within_budget_resolution": verdict_6b.within_budget_resolution,
                "stage6b_verdict_reason": verdict_6b.reason,
                "verdicts_agree": (verdict.status == verdict_6b.status
                                   and verdict.reason == verdict_6b.reason),
                "process_witness": observed,
                "outcome": {k: v for k, v in out.items() if k != "truth"},
                "oracle_truth": out["truth"],
                "process_events": actors.log,
                "downloads": sim.download_log,
                "plc_writes": sim.plc.write_log,
                "reefer_commands": sim.gateway.command_log,
                "granted_admission": True, "granted_target_identification": True,
                "experimental": True}
    finally:
        for closer in (actors.close, listener.close, sim.stop):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(.2)
