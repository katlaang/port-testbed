"""Stage 3 features, the rule baseline, and the collector's normalization.

Changes from stage 2, fixed before any stage 3 data: reefer quantities are fractions of the
reefers observed rather than counts, so one silent reefer does not move a feature outside its
training range; crane features are added. The incident type, persistence and noise level are
never features.
"""
from __future__ import annotations

import modbus_plc as mb
from process import CRANE_RATED_T, REEFER_BAND_C
from sim import REEFER_PERIOD  # noqa: F401

FEATURES_V3 = ("t1_level_m", "t2_level_m", "t1_rate_m_per_min", "q_in", "q_pump", "q_out", "pump_on", "pump_enable",
               "hh_deviation_m", "reefer_mismatch_frac", "reefer_out_of_band_frac", "reefer_max_deviation_c",
               "reefer_mismatch_warming_c_per_min", "crane_limit_deviation_t", "crane_max_load_t",
               "ambient_c", "planned_cargo_change", "restart_s")
CRANE_NUMERIC = ("Load_t", "HoistSpeed_mps", "MotorCurrent_A", "OverloadLimit_t")


def normalize_v3(polls: dict, crane_ids: list[str]) -> dict | None:
    """What the production collector passes on: tank registers with the expected map version,
    well-formed reefer reports, and cranes with every numeric node. None if any subsystem is
    missing entirely."""
    out = {}
    for p in ("A", "B"):
        regs = polls[p]["registers"]
        if regs is None or len(regs) != mb.IR_COUNT or regs[mb.IR_MAP_VERSION] != mb.MAP_VERSION:
            return None
        reefers = {c: b for c, b in polls[p]["reefers"].items()
                   if b.get("schema") == "reefer_v1" and b.get("container_id") == c
                   and all(isinstance(b.get(k), (int, float)) for k in ("temp_c", "setpoint_c", "ts"))}
        cranes = {c: b for c, b in (polls[p].get("cranes") or {}).items()
                  if c in crane_ids and all(isinstance(b.get(n), (int, float)) for n in CRANE_NUMERIC)}
        if not reefers or (crane_ids and not cranes):
            return None
        out[p] = {"registers": regs, "reefers": reefers, "cranes": cranes}
    return out


def extract_v3(polls: dict, cfg: dict, golden_hh_m: float, manifest: dict[str, float]) -> dict:
    a, b = polls["A"]["registers"], polls["B"]["registers"]
    ra, rb = polls["A"]["reefers"], polls["B"]["reefers"]
    ca, cb = polls["A"]["cranes"], polls["B"]["cranes"]
    clk = lambda r: (r[mb.IR_CLOCK_HI] << 16) | r[mb.IR_CLOCK_LO]  # noqa: E731
    dt_min = max(1e-6, (clk(b) - clk(a)) / 60)
    seen = [c for c in rb if c in manifest]
    mismatch = [c for c in seen if abs(rb[c]["setpoint_c"] - manifest[c]) > 0.05]
    devs = [abs(rb[c]["temp_c"] - manifest[c]) for c in seen]
    warming = [(rb[c]["temp_c"] - ra[c]["temp_c"]) / max(1e-6, (rb[c]["ts"] - ra[c]["ts"]) / 60)
               for c in mismatch if c in ra and rb[c]["ts"] > ra[c]["ts"]]
    n = max(1, len(seen))
    loads = [x["Load_t"] for x in list(ca.values()) + list(cb.values())]
    return {
        "t1_level_m": b[mb.IR_T1_CM] / 100, "t2_level_m": b[mb.IR_T2_CM] / 100,
        "t1_rate_m_per_min": (b[mb.IR_T1_CM] - a[mb.IR_T1_CM]) / 100 / dt_min,
        "q_in": b[mb.IR_QIN] / 1000, "q_pump": b[mb.IR_QPUMP] / 1000, "q_out": b[mb.IR_QOUT] / 1000,
        "pump_on": b[mb.IR_PUMP_ON], "pump_enable": b[mb.IR_PUMP_ENABLE],
        "hh_deviation_m": b[mb.IR_HH_CM] / 100 - golden_hh_m,
        "reefer_mismatch_frac": len(mismatch) / n,
        "reefer_out_of_band_frac": sum(d > REEFER_BAND_C for d in devs) / n,
        "reefer_max_deviation_c": max(devs) if devs else 0.0,
        "reefer_mismatch_warming_c_per_min": max(warming) if warming else 0.0,
        "crane_limit_deviation_t": max((abs(x["OverloadLimit_t"] - CRANE_RATED_T) for x in cb.values()), default=0.0),
        "crane_max_load_t": max(loads, default=0.0),
        "ambient_c": cfg["ambient"], "planned_cargo_change": int("legit_change_at" in cfg),
        "restart_s": cfg["restart_s"],
    }


def rule(feat: dict) -> str:
    """Deterministic baseline: if any configuration read-back deviates from its golden or manifest
    value, restore it; also block the engineering path unless a planned cargo change needs it."""
    deviated = (abs(feat["hh_deviation_m"]) > 0.005 or feat["pump_enable"] == 0
                or feat["reefer_mismatch_frac"] > 0 or feat["crane_limit_deviation_t"] > 0.05)
    if not deviated:
        return "monitor_only"
    return "restore_config" if feat["planned_cargo_change"] else "isolate_and_restore"
