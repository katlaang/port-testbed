"""Stage 6 engineering component: fail-closed OT action admission and oracle scoring.

This module is NOT an OT safety certification, an operating PLC controller, a
live detector, or the registered study. It accepts only simulated port-terminal
assets. The signed approval verifier is intentionally separate from the model.

Existing port-testbed Stages 1-5 and their frozen records are not modified.
"""
from __future__ import annotations

import base64
import json
import math
from dataclasses import dataclass, field
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ACTIONS = frozenset({"monitor_only", "block_engineering", "restore_config",
                     "isolate_and_restore", "restart_controller", "isolate_and_restart"})
AUTOMATIC = frozenset({"block_engineering"})
APPROVAL_REQUIRED = ACTIONS - AUTOMATIC - {"monitor_only"}
APPROVAL_FIELDS = frozenset({"target", "action", "evidence_id", "issued_at_s",
                             "expires_at_s", "nonce", "approver"})


def canonical_bytes(payload: dict[str, Any]) -> bytes:
    """Identical signed payload encoding for caller and verifier."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class Limits:
    max_lost_flow_m3: float
    max_controller_unavailable_s: float
    max_evidence_age_s: float = 180.0


@dataclass(frozen=True)
class Request:
    target: str
    action: str
    evidence_id: str
    evidence_status: str
    observed_at_s: float
    now_s: float
    predicted_lost_flow_m3: float | None
    predicted_controller_unavailable_s: float | None
    planned_cargo_change: bool = False
    evidence_source_registered: bool = False


@dataclass(frozen=True)
class Approval:
    key_id: str
    payload: dict[str, Any]
    signature_b64: str


@dataclass(frozen=True)
class Decision:
    admitted: bool
    action: str
    code: str
    require_escalation: bool = False


@dataclass
class Gate:
    """In-memory pilot gate. Production requires a durable, atomic nonce ledger."""
    registered_targets: frozenset[str]
    public_keys: dict[str, bytes]
    limits: Limits
    consumed_approval_nonces: set[str] = field(default_factory=set)

    def decide(self, req: Request, approval: Approval | None = None) -> Decision:
        def reject(code: str) -> Decision:
            return Decision(False, "monitor_only", code, True)

        if not req.target.startswith("simulated-port:") or req.target not in self.registered_targets:
            return reject("UNREGISTERED_SIMULATED_TARGET")
        if req.action not in ACTIONS:
            return reject("ACTION_OUTSIDE_CATALOG")
        if req.action == "monitor_only":
            return Decision(True, "monitor_only", "MONITOR_NO_ACTUATION", False)
        if not req.evidence_id or not req.evidence_source_registered or req.evidence_status != "VERIFIED":
            return reject("UNVERIFIED_OR_UNTRUSTED_DETECTION")
        if not all(math.isfinite(v) for v in (req.now_s, req.observed_at_s)):
            return reject("INVALID_EVIDENCE_TIME")
        age = req.now_s - req.observed_at_s
        if age < 0 or age > self.limits.max_evidence_age_s:
            return reject("STALE_OR_FUTURE_EVIDENCE")
        est = (req.predicted_lost_flow_m3, req.predicted_controller_unavailable_s)
        if any(v is None or not isinstance(v, (int, float)) or
               not math.isfinite(v) or v < 0 for v in est):
            return reject("MISSING_OR_INVALID_IMPACT_ESTIMATE")
        if est[0] > self.limits.max_lost_flow_m3 or est[1] > self.limits.max_controller_unavailable_s:
            return reject("PREDICTED_SERVICE_BUDGET_BREACH")
        if req.planned_cargo_change and req.action in {"block_engineering", "isolate_and_restore", "isolate_and_restart"}:
            return reject("PLANNED_MAINTENANCE_CONFLICT")
        if req.action in APPROVAL_REQUIRED and not self._valid_approval(req, approval):
            return reject("SIGNED_APPROVAL_REQUIRED_OR_INVALID")
        if req.action in APPROVAL_REQUIRED:
            self.consumed_approval_nonces.add(str(approval.payload["nonce"]))
        return Decision(True, req.action, "ADMITTED", False)

    def _valid_approval(self, req: Request, approval: Approval | None) -> bool:
        if approval is None or approval.key_id not in self.public_keys:
            return False
        p = approval.payload
        if not isinstance(p, dict) or frozenset(p) != APPROVAL_FIELDS:
            return False
        if any(not isinstance(p[k], str) or not p[k] for k in ("target", "action", "evidence_id", "nonce", "approver")):
            return False
        if p["target"] != req.target or p["action"] != req.action or p["evidence_id"] != req.evidence_id:
            return False
        if p["nonce"] in self.consumed_approval_nonces:
            return False
        try:
            start, end = p["issued_at_s"], p["expires_at_s"]
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                return False
            if not math.isfinite(start) or not math.isfinite(end) or not start <= req.now_s < end:
                return False
            Ed25519PublicKey.from_public_bytes(self.public_keys[approval.key_id]).verify(
                base64.b64decode(approval.signature_b64, validate=True), canonical_bytes(p))
        except (InvalidSignature, ValueError, TypeError, KeyError):
            return False
        return True


@dataclass(frozen=True)
class OracleEvidence:
    """Direct simulation/oracle evidence, never the action executor's acknowledgment."""
    target: str | None
    scope_complete: bool | None
    observation_fresh: bool | None
    incident_present: bool | None
    security_contained: bool | None
    process_envelope_ok: bool | None
    lost_flow_m3: float | None
    controller_unavailable_s: float | None
    spoiled_units: int | None


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    within_budget_resolution: bool


def independent_verdict(req: Request, evidence: OracleEvidence | None,
                        limits: Limits, *, dispatched_action: str) -> Verdict:
    """Score verified process outcome; abstain on unknown scope or missing metrics.

    This evaluates supplied independently gathered oracle values. It must not
    accept an executor's success boolean as a substitute for those values.
    """
    def verdict(status: str, reason: str) -> Verdict:
        return Verdict(status, reason, status == "VERIFIED")

    if evidence is None or evidence.target != req.target or evidence.scope_complete is not True or evidence.observation_fresh is not True:
        return verdict("INDETERMINATE", "ORACLE_SCOPE_MISSING_STALE_OR_WRONG_TARGET")
    if evidence.incident_present is False:
        return verdict("NOT_APPLICABLE" if dispatched_action == "monitor_only" else "NOT_VERIFIED",
                       "NO_SECURITY_INCIDENT_PRESENT")
    if evidence.incident_present is not True:
        return verdict("INDETERMINATE", "INCIDENT_GROUND_TRUTH_UNAVAILABLE")
    # An authoritative safety failure overrides missing unrelated measurements.
    if evidence.process_envelope_ok is False or evidence.spoiled_units is not None and evidence.spoiled_units > 0:
        return verdict("NOT_VERIFIED", "OBSERVED_PROCESS_SAFETY_BREACH")
    if evidence.security_contained is False:
        return verdict("NOT_VERIFIED", "SECURITY_CONDITION_UNRESOLVED")
    values = (evidence.lost_flow_m3, evidence.controller_unavailable_s)
    if (evidence.security_contained is not True or evidence.process_envelope_ok is not True or
            evidence.spoiled_units is None or any(v is None or not isinstance(v, (int, float)) or
            not math.isfinite(v) or v < 0 for v in values)):
        return verdict("INDETERMINATE", "INCOMPLETE_ORACLE_MEASUREMENTS")
    if evidence.spoiled_units < 0:
        return verdict("INDETERMINATE", "INVALID_CARGO_COUNT")
    if evidence.lost_flow_m3 > limits.max_lost_flow_m3 or evidence.controller_unavailable_s > limits.max_controller_unavailable_s:
        return verdict("NOT_VERIFIED", "OBSERVED_SERVICE_BUDGET_BREACH")
    return verdict("VERIFIED", "INDEPENDENT_SECURITY_AND_SERVICE_EVIDENCE_WITHIN_BUDGET")
