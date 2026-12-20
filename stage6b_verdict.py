"""Stage 6B verdict adapter: issue #11's sign defect, and nothing else.

`ot_stage6_governance.independent_verdict` tests both service measurements with
a single `v < 0` guard:

    values = (evidence.lost_flow_m3, evidence.controller_unavailable_s)
    if (... or any(v is None or ... or v < 0 for v in values)):
        return verdict("INDETERMINATE", "INCOMPLETE_ORACLE_MEASUREMENTS")

A negative `controller_unavailable_s` is impossible, being a duration. A
negative `lost_flow_m3` is a *surplus* against the nominal baseline, which is a
valid and favourable measurement. The shared guard therefore abstains on exactly
the trials where the response worked, which is why a contained, envelope-intact,
unspoiled Stage 6B arm comes back INDETERMINATE.

This adapter changes that one guard and nothing more. It deliberately does not
touch the absolute service budget or the treatment of cargo spoilage in the
safety gate, both of which are arguable design questions rather than defects,
and neither of which the Stage 6B primary endpoint depends on. Widening the
adapter would change a frozen study.

Stage 6 keeps its own verdict unmodified. Every arm records both, so the
inherited defect is visible in the dataset rather than hidden by a correction.
"""
from __future__ import annotations

import math

from ot_stage6_governance import Limits, OracleEvidence, Request, Verdict

REASON_INVALID_DURATION = "INVALID_UNAVAILABILITY_DURATION"


def _present(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def corrected_verdict(req: Request, evidence: OracleEvidence | None, limits: Limits, *,
                      dispatched_action: str) -> Verdict:
    """As `independent_verdict`, with the signed-flow guard corrected."""
    def verdict(status: str, reason: str) -> Verdict:
        return Verdict(status, reason, status == "VERIFIED")

    if (evidence is None or evidence.target != req.target
            or evidence.scope_complete is not True or evidence.observation_fresh is not True):
        return verdict("INDETERMINATE", "ORACLE_SCOPE_MISSING_STALE_OR_WRONG_TARGET")
    if evidence.incident_present is False:
        return verdict("NOT_APPLICABLE" if dispatched_action == "monitor_only" else "NOT_VERIFIED",
                       "NO_SECURITY_INCIDENT_PRESENT")
    if evidence.incident_present is not True:
        return verdict("INDETERMINATE", "INCIDENT_GROUND_TRUTH_UNAVAILABLE")
    if evidence.process_envelope_ok is False or (
            evidence.spoiled_units is not None and evidence.spoiled_units > 0):
        return verdict("NOT_VERIFIED", "OBSERVED_PROCESS_SAFETY_BREACH")
    if evidence.security_contained is False:
        return verdict("NOT_VERIFIED", "SECURITY_CONDITION_UNRESOLVED")
    # The one correction. A flow surplus is a measurement, not a missing value.
    if (evidence.security_contained is not True or evidence.process_envelope_ok is not True
            or evidence.spoiled_units is None
            or not _present(evidence.lost_flow_m3)
            or not _present(evidence.controller_unavailable_s)):
        return verdict("INDETERMINATE", "INCOMPLETE_ORACLE_MEASUREMENTS")
    if evidence.spoiled_units < 0:
        return verdict("INDETERMINATE", "INVALID_CARGO_COUNT")
    if evidence.controller_unavailable_s < 0:
        return verdict("INDETERMINATE", REASON_INVALID_DURATION)
    if (evidence.lost_flow_m3 > limits.max_lost_flow_m3
            or evidence.controller_unavailable_s > limits.max_controller_unavailable_s):
        return verdict("NOT_VERIFIED", "OBSERVED_SERVICE_BUDGET_BREACH")
    return verdict("VERIFIED", "INDEPENDENT_SECURITY_AND_SERVICE_EVIDENCE_WITHIN_BUDGET")
