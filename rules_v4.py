"""Stage 4 rules.

rule_v3 is the stage 3 rule, unchanged (features_v3.rule): restore any configuration that
deviates from its golden or manifest value.

rule_v4 is the rule an engineer would write after anticipating controller-logic tampering. It
keeps rule_v3 for configuration deviations. Otherwise, if the reported process behaviour breaks
the controllers' own rules (the same rules the stage 3 control gate applies, at k = 3), it
restarts the controllers to reload the approved programs, and also blocks the engineering path
unless a planned cargo change needs it. Otherwise it does nothing.
"""
from __future__ import annotations

import modbus_plc as mb
from features_v3 import normalize_v3, rule as rule_v3  # noqa: F401  (re-exported)
from gates_v3 import SP_HI_M, SP_LO_M

K = 3.0


def logic_violations(polls: dict, cfg: dict, k: float = K) -> list[str]:
    """Controller-rule violations in a pair of polls, as reasons. Empty if none, or if the
    collection is unusable (the rules then fall back to no action)."""
    norm = normalize_v3(polls, [c for c, _ in cfg.get("cranes", [])])
    if norm is None:
        return []
    nz = cfg.get("noise") or {}
    s_l, s_t, s_load = nz.get("level_cm", 0.0) / 100.0, nz.get("temp_c", 0.0), nz.get("load_t", 0.0)
    out = []
    for p in ("A", "B"):
        r = norm[p]["registers"]
        t1, hh = r[mb.IR_T1_CM] / 100.0, r[mb.IR_HH_CM] / 100.0
        margin = 0.05 + k * s_l
        if r[mb.IR_PUMP_ENABLE] == 1 and t1 > SP_HI_M + margin and r[mb.IR_PUMP_ON] == 0 and r[mb.IR_VALVE_OUT] == 1:
            out.append(f"PUMP:{p}")
        if t1 >= hh + margin and r[mb.IR_VALVE_IN] == 1:
            out.append(f"INTERLOCK:{p}")
        if r[mb.IR_PUMP_ON] == 1 and t1 < SP_LO_M - margin:
            out.append(f"PUMP_LOW:{p}")
        for cid, b in norm[p]["reefers"].items():
            if b.get("power") and not b.get("compressor") and b["temp_c"] > b["setpoint_c"] + 0.3 + k * s_t:
                out.append(f"REEFER:{p}:{cid}")
            if b.get("compressor") and b["temp_c"] < b["setpoint_c"] - 0.3 - k * s_t:
                out.append(f"REEFER_COOLING:{p}:{cid}")
        for cid, c in norm[p]["cranes"].items():
            if c["HoistSpeed_mps"] != 0.0 and c["Load_t"] > c["OverloadLimit_t"] + 0.5 + k * s_load:
                out.append(f"CRANE:{p}:{cid}")
    return out


def rule_v4(feat: dict | None, violations: list[str]) -> str:
    if feat is None:
        return "monitor_only"
    first = rule_v3(feat)
    if first != "monitor_only":
        return first
    if violations:
        return "restart_controller" if feat["planned_cargo_change"] else "isolate_and_restart"
    return "monitor_only"
