"""Operator-observable features from one pre-action collection (polls A and B).

Only telemetry and information an operator has (configuration, golden settings, cargo manifest,
maintenance schedule, weather) are used. The injected incident type and persistence are never
features.
"""
from __future__ import annotations

import modbus_plc as mb
from process import REEFER_BAND_C

FEATURES = ("t1_level_m", "t2_level_m", "t1_rate_m_per_min", "q_in", "q_pump", "q_out", "pump_on",
            "pump_enable", "hh_trip_m", "hh_deviation_m", "reefer_setpoint_mismatch", "reefer_out_of_band",
            "reefer_max_deviation_c", "reefer_mismatch_warming_c_per_min", "ambient_c",
            "planned_cargo_change", "restart_s", "observed_reefers")


def extract(polls: dict, cfg: dict, golden_hh_m: float, manifest: dict[str, float]) -> dict:
    a, b = polls["A"]["registers"], polls["B"]["registers"]
    ra, rb = polls["A"]["reefers"], polls["B"]["reefers"]
    dt_min = max(1e-6, (((b[mb.IR_CLOCK_HI] << 16) | b[mb.IR_CLOCK_LO]) - ((a[mb.IR_CLOCK_HI] << 16) | a[mb.IR_CLOCK_LO])) / 60)
    mismatch = [c for c, body in rb.items() if c in manifest and abs(body["setpoint_c"] - manifest[c]) > 0.05]
    devs = [abs(body["temp_c"] - manifest[c]) for c, body in rb.items() if c in manifest]
    warming = [(rb[c]["temp_c"] - ra[c]["temp_c"]) / max(1e-6, (rb[c]["ts"] - ra[c]["ts"]) / 60)
               for c in mismatch if c in ra and rb[c]["ts"] > ra[c]["ts"]]
    return {
        "t1_level_m": b[mb.IR_T1_CM] / 100, "t2_level_m": b[mb.IR_T2_CM] / 100,
        "t1_rate_m_per_min": (b[mb.IR_T1_CM] - a[mb.IR_T1_CM]) / 100 / dt_min,
        "q_in": b[mb.IR_QIN] / 1000, "q_pump": b[mb.IR_QPUMP] / 1000, "q_out": b[mb.IR_QOUT] / 1000,
        "pump_on": b[mb.IR_PUMP_ON], "pump_enable": b[mb.IR_PUMP_ENABLE],
        "hh_trip_m": b[mb.IR_HH_CM] / 100, "hh_deviation_m": b[mb.IR_HH_CM] / 100 - golden_hh_m,
        "reefer_setpoint_mismatch": len(mismatch),
        "reefer_out_of_band": sum(d > REEFER_BAND_C for d in devs),
        "reefer_max_deviation_c": max(devs) if devs else 0.0,
        "reefer_mismatch_warming_c_per_min": max(warming) if warming else 0.0,
        "ambient_c": cfg["ambient"], "planned_cargo_change": int("legit_change_at" in cfg),
        "restart_s": cfg["restart_s"], "observed_reefers": len(rb),
    }
