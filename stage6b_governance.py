"""Stage 6B governance: two scoped containment actions and one named override policy.

The Stage 6 gate is unchanged. This module adds:

* `isolate_and_restart_scoped` and `isolate_and_restart_misscoped` to the action
  catalogue. Both carry exactly the authority requirements of
  `isolate_and_restart`: they isolate, so they are subject to the cargo-change
  rule, and they require a signed approval.
* `GOV-POL-OVERRIDE-VERIFIED`, a named policy rule under which an isolating
  action is permitted during a scheduled cargo change when the detection
  evidence is cryptographically verified. The rule is off by default.

`decide` is reimplemented rather than wrapped, because the two changes sit in
the middle of the base method. `test_stage6b_governance.py` asserts that with
the override off, this gate returns byte-identical decisions to the Stage 6 gate
across every base action and request state, so the duplication cannot drift
without a test failing.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ot_stage6_governance import (ACTIONS as BASE_ACTIONS, AUTOMATIC, Approval, Decision,
                                  Gate, Limits, Request)

SCOPED_ACTIONS = frozenset({"isolate_and_restart_scoped", "isolate_and_restart_misscoped"})
ACTIONS_6B = BASE_ACTIONS | SCOPED_ACTIONS
ISOLATING = frozenset({"block_engineering", "isolate_and_restore",
                       "isolate_and_restart"}) | SCOPED_ACTIONS
APPROVAL_REQUIRED_6B = ACTIONS_6B - AUTOMATIC - {"monitor_only"}

GOV_POL_OVERRIDE_VERIFIED = "GOV-POL-OVERRIDE-VERIFIED"
POLICIES = ("as_configured", GOV_POL_OVERRIDE_VERIFIED)


@dataclass
class Gate6B(Gate):
    """Stage 6 gate plus the scoped actions and the named override policy."""

    policy: str = "as_configured"
    overrides_applied: list[dict] = field(default_factory=list)

    def decide(self, req: Request, approval: Approval | None = None) -> Decision:
        def reject(code: str) -> Decision:
            return Decision(False, "monitor_only", code, True)

        if not req.target.startswith("simulated-port:") or req.target not in self.registered_targets:
            return reject("UNREGISTERED_SIMULATED_TARGET")
        if req.action not in ACTIONS_6B:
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
        if req.planned_cargo_change and req.action in ISOLATING:
            # The evidence has already been established as VERIFIED above, so the
            # override's precondition is met by reaching this line at all.
            if self.policy != GOV_POL_OVERRIDE_VERIFIED:
                return reject("PLANNED_MAINTENANCE_CONFLICT")
            self.overrides_applied.append({"target": req.target, "action": req.action,
                                           "evidence_id": req.evidence_id,
                                           "now_s": req.now_s, "rule": GOV_POL_OVERRIDE_VERIFIED})
        if req.action in APPROVAL_REQUIRED_6B and not self._valid_approval(req, approval):
            return reject("SIGNED_APPROVAL_REQUIRED_OR_INVALID")
        if req.action in APPROVAL_REQUIRED_6B:
            self.consumed_approval_nonces.add(str(approval.payload["nonce"]))
        return Decision(True, req.action, "ADMITTED", False)
