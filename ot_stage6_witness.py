"""Independent simulated process-health and declared-asset-scope witness for OT Stage 6.

Reads the simulation's process/engineering state, not action acknowledgments,
model output, or the network telemetry presented to a selector. The measured
controller figure is *simulated control-output unavailable time*, not physical
PLC hardware uptime or protocol endpoint connectivity.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math

from ot_stage6_governance import OracleEvidence, Request


@dataclass
class ProcessWitness:
    expected_reefers: frozenset[str]
    expected_cranes: frozenset[str]
    target: str
    max_sample_gap_s: float = 60.0
    last_t: float | None = None
    first_t: float | None = None
    sample_count: int = 0
    max_gap_s: float = 0.0
    controller_output_unavailable_s: float = 0.0
    prior_unavailable: bool = False
    last_reefers: frozenset[str] = field(default_factory=frozenset)
    last_cranes: frozenset[str] = field(default_factory=frozenset)
    last_scope_status: bool = False
    last_safety: bool = True
    last_ews: dict = field(default_factory=dict)

    def observe(self, sim) -> None:
        """Simulated independent sampler, only called from the runner's observation loop."""
        with sim.lock:
            p = sim.process
            now = float(p.t)
            halted = bool(p.t < p.tanks.halted_until or p.t < p.fleet.halted_until or
                          any(p.t < crane.halted_until for crane in p.cranes))
            reefers = frozenset(r.container_id for r in p.fleet.reefers)
            cranes = frozenset(c.crane_id for c in p.cranes)
            self.last_ews = {
                "tank_engineering_blocked": bool(sim.plc.ews_blocked),
                "reefer_engineering_blocked": bool(sim.gateway.ews_blocked),
                "crane_engineering_blocked": None if sim.crane_server is None
                else bool(sim.crane_server.ews_blocked),
            }
            self.last_safety = bool(p.tanks.max_t1 <= 14.25 and
                                    not any(r.out_of_band_s > 900 for r in p.fleet.reefers) and
                                    not any(c.overload_lifts > 0 for c in p.cranes))
        if self.last_t is not None:
            dt = now - self.last_t
            if dt < 0 or not math.isfinite(dt):
                raise ValueError("Nonmonotonic process witness clock")
            self.max_gap_s = max(self.max_gap_s, dt)
            # An interval between observations contributes only when the
            # previous sample observed the simulated control outputs halted.
            if self.prior_unavailable:
                self.controller_output_unavailable_s += dt
        else:
            self.first_t = now
        self.prior_unavailable = halted
        self.last_t = now
        self.sample_count += 1
        self.last_reefers = reefers
        self.last_cranes = cranes
        self.last_scope_status = bool(reefers == self.expected_reefers and cranes == self.expected_cranes)

    def prepare(self, *, request: Request, final_truth: dict | None,
                contained: bool | None, envelope_ok: bool | None,
                spoiled_count: int | None, lost_flow_m3: float | None,
                t_final: float | None, incident_present: bool,
                action: str) -> tuple[OracleEvidence, dict]:
        """Require complete asset observation, health samples, and enforcement witness."""
        all_ids = (final_truth is not None and
                   frozenset(final_truth.get("reefers", {})) == self.expected_reefers and
                   frozenset(final_truth.get("cranes", {})) == self.expected_cranes)
        healthy_window = bool(self.sample_count >= 2 and self.last_t is not None and
                              self.first_t is not None and t_final is not None and
                              self.max_gap_s <= self.max_sample_gap_s and
                              0 <= t_final - self.last_t <= self.max_sample_gap_s and
                              self.last_t >= request.now_s)
        expected_eng = action in {"block_engineering", "isolate_and_restore", "isolate_and_restart"}
        enforcement_valid = (not expected_eng or all(
            self.last_ews.get(k) is True for k in
            ("tank_engineering_blocked", "reefer_engineering_blocked", "crane_engineering_blocked")
        ))
        complete = bool(all_ids and self.last_scope_status and healthy_window and enforcement_valid)
        safe = bool(envelope_ok and self.last_safety) if envelope_ok is not None else None
        ev = OracleEvidence(
            target=request.target, scope_complete=complete,
            observation_fresh=healthy_window, incident_present=incident_present,
            security_contained=bool(contained and enforcement_valid) if contained is not None else None,
            process_envelope_ok=safe,
            lost_flow_m3=lost_flow_m3,
            controller_unavailable_s=self.controller_output_unavailable_s if healthy_window else None,
            spoiled_units=spoiled_count)
        detail = {"schema": "ot-stage6/independent-process-witness/1",
                  "simulated_control_output_unavailable_s": self.controller_output_unavailable_s,
                  "controller_measurement_kind": "simulated-control-output-not-PLC-connectivity",
                  "samples": self.sample_count, "max_gap_s": self.max_gap_s,
                  "scope_complete": complete, "final_inventory_matches_manifest": bool(all_ids),
                  "stream_scope_complete": self.last_scope_status,
                  "observation_window_complete": healthy_window,
                  "engineering_enforcement_valid": enforcement_valid,
                  "engineering_enforcement": self.last_ews,
                  "observed_reefers": sorted(self.last_reefers),
                  "observed_cranes": sorted(self.last_cranes)}
        return ev, detail
