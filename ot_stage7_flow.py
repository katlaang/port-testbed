"""Stage 7 development-only accounting for signed OT flow deviations.

The original Stage 6 verifier, raw records, locked code, and scored results
MUST stay unchanged. This module fixes a semantic mismatch in a NEW verifier:
the oracle records signed shortfall relative to baseline, while the Stage 6
budget expected a nonnegative service-loss amount.

A surplus in one stream may not cancel a shortfall in another stream.
No cost is claimed from a signed baseline deviation alone.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

from ot_stage6_governance import (
    Limits, OracleEvidence, Request, Verdict, independent_verdict,
)


@dataclass(frozen=True)
class SignedFlow:
    """Signed oracle deviations: baseline minus actual, in cubic meters."""
    lost_discharge_m3: float
    lost_delivery_m3: float

    def __post_init__(self) -> None:
        for value in (self.lost_discharge_m3, self.lost_delivery_m3):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("Flow witness must supply two finite numeric components")

    @property
    def signed_total_m3(self) -> float:
        return float(self.lost_discharge_m3 + self.lost_delivery_m3)

    @property
    def nonoffsetting_shortfall_m3(self) -> float:
        """Nonnegative lost output. A surplus cannot mask lost output elsewhere."""
        return float(max(0.0, self.lost_discharge_m3) +
                     max(0.0, self.lost_delivery_m3))

    @property
    def surplus_m3(self) -> float:
        return float(max(0.0, -self.lost_discharge_m3) +
                     max(0.0, -self.lost_delivery_m3))


def verified_flow_verdict(
    req: Request, evidence: OracleEvidence | None,
    flow: SignedFlow | None, limits: Limits, *, dispatched_action: str,
) -> Verdict:
    """Evaluate an independently observed outcome using explicit loss semantics.

    Every OTHER prerequisite, including scope, true incident, containment,
    physical safety, cargo and controller output availability, is still checked
    by the existing independent verifier. No actuator acknowledgment is used.

    Missing signed measurements MUST abstain. A negative signed deviation is
    not itself invalid. This module is *not* the frozen Stage 6 experiment.
    """
    if evidence is None:
        return Verdict("INDETERMINATE", "INDEPENDENT_ORACLE_EVIDENCE_MISSING", False)
    if flow is None:
        # An independently observed security/safety failure must remain a
        # definitive NOT_VERIFIED even when flow measurement was lost.
        return independent_verdict(
            req, replace(evidence, lost_flow_m3=None),
            limits, dispatched_action=dispatched_action,
        )
    try:
        actual_shortfall = flow.nonoffsetting_shortfall_m3
    except (ValueError, OverflowError):
        return Verdict("INDETERMINATE", "INVALID_SIGNED_FLOW", False)
    return independent_verdict(
        req, replace(evidence, lost_flow_m3=actual_shortfall),
        limits, dispatched_action=dispatched_action,
    )
