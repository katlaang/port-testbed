"""Stage 3 gates. Tolerances scale with the configuration's documented sensor noise and a
multiplier k (registered k = 3; the evaluation also sweeps k for a detection curve).

  syntactic_v3      stage 2 syntactic checks, plus every crane present, numeric, in range and
                    fresh against the collection window
  consistency_v3    + tank mass balance, reefer thermal bound, crane motor-current model, and
                    unit serials of reefers and cranes against the asset inventory
  control_v3        + control-logic consistency: the controllers' own rules applied to the
                    reported values (pump must run above its start level when enabled; inlet
                    must be closed at the trip level; a powered reefer above its setpoint must
                    be cooling, and one below it may not be; the pump may not run below its stop
                    level; a crane may not be hoisting more than its overload limit)
"""
from __future__ import annotations

import math

import gates
import modbus_plc as mb
from process import CRANE_I0_A, CRANE_K_A, T1_AREA, T2_AREA, TAU_COOL_S, TAU_WARM_S
from sim import CRANE_PERIOD

SKEW_S = gates.SKEW_S
CRANE_NUMERIC = ("Load_t", "HoistSpeed_mps", "MotorCurrent_A", "OverloadLimit_t")
SP_HI_M, SP_LO_M = 11.0, 8.0


def _clock(regs):
    return (regs[mb.IR_CLOCK_HI] << 16) | regs[mb.IR_CLOCK_LO]


def syntactic_v3(coll: dict, inventory: dict, crane_ids: list[str]) -> tuple[bool, str]:
    reefer_inv = {k: v for k, v in inventory.items() if k not in crane_ids}
    ok, why = gates.syntactic(coll, reefer_inv)
    if not ok:
        return ok, why
    for p in ("A", "B"):
        lo, hi = coll["window"][p]
        cranes = coll["polls"][p].get("cranes") or {}
        for cid in crane_ids:
            body = cranes.get(cid)
            if body is None or not all(isinstance(body.get(n), (int, float)) for n in CRANE_NUMERIC):
                return False, f"CRANE_MISSING:{p}:{cid}"
            if not (0 <= body["Load_t"] <= 100 and 0 <= body["MotorCurrent_A"] <= 5000 and 0 < body["OverloadLimit_t"] <= 100):
                return False, f"CRANE_RANGE:{p}:{cid}"
            if body.get("ts") is None or not lo - CRANE_PERIOD - SKEW_S <= body["ts"] <= hi + SKEW_S:
                return False, f"CRANE_NOT_FRESH:{p}:{cid}"
    return True, "ADMITTED"


def consistency_v3(coll: dict, inventory: dict, crane_ids: list[str], ambient: float, noise: dict, k: float) -> tuple[bool, str]:
    ok, why = syntactic_v3(coll, inventory, crane_ids)
    if not ok:
        return ok, why
    s_l = noise.get("level_cm", 0.0) / 100.0
    s_q = noise.get("flow_ls", 0.0) / 1000.0
    s_t = noise.get("temp_c", 0.0)
    s_load, s_i = noise.get("load_t", 0.0), noise.get("current_a", 0.0)
    a, b = coll["polls"]["A"]["registers"], coll["polls"]["B"]["registers"]
    dt = _clock(b) - _clock(a)
    q = lambda r, i: r[i] / 1000.0  # noqa: E731
    for tank, area, (i_in, i_out), lvl in (("T1", T1_AREA, (mb.IR_QIN, mb.IR_QPUMP), mb.IR_T1_CM),
                                           ("T2", T2_AREA, (mb.IR_QPUMP, mb.IR_QOUT), mb.IR_T2_CM)):
        tol = 0.02 + k * math.sqrt(2 * s_l ** 2 + (math.sqrt(2) * s_q * dt / area) ** 2)
        lo, hi = sorted(((q(a, i_in) - q(a, i_out)) * dt / area, (q(b, i_in) - q(b, i_out)) * dt / area))
        delta = (b[lvl] - a[lvl]) / 100.0
        if not lo - tol <= delta <= hi + tol:
            return False, f"MASS_BALANCE:{tank}"
    ra, rb = coll["polls"]["A"]["reefers"], coll["polls"]["B"]["reefers"]
    for cid, serial in inventory.items():
        if cid in crane_ids:
            continue
        if rb[cid].get("unit_serial") != serial or ra[cid].get("unit_serial") != serial:
            return False, f"INVENTORY_MISMATCH:{cid}"
        dts = max(rb[cid]["ts"] - ra[cid]["ts"], 0)
        ta = ra[cid]["temp_c"]
        bound = (abs(ra[cid]["setpoint_c"] - ta) / TAU_COOL_S + abs(ambient - ta) / TAU_WARM_S) * dts + 0.3 + k * math.sqrt(2) * s_t
        if abs(rb[cid]["temp_c"] - ta) > bound:
            return False, f"THERMAL_RATE:{cid}"
    for p in ("A", "B"):
        for cid in crane_ids:
            c = coll["polls"][p]["cranes"][cid]
            if c.get("UnitSerial") != inventory.get(cid):
                return False, f"INVENTORY_MISMATCH:{cid}"
            if c["MotorCurrent_A"] == 0.0 and c["HoistSpeed_mps"] == 0.0:
                continue   # controller halted
            expected = CRANE_I0_A + CRANE_K_A * c["Load_t"] * abs(c["HoistSpeed_mps"])
            tol = 5.0 + k * math.sqrt(s_i ** 2 + (CRANE_K_A * s_load * abs(c["HoistSpeed_mps"])) ** 2)
            if abs(c["MotorCurrent_A"] - expected) > tol:
                return False, f"CRANE_CURRENT:{p}:{cid}"
    return True, "ADMITTED"


def control_v3(coll: dict, inventory: dict, crane_ids: list[str], ambient: float, noise: dict, k: float) -> tuple[bool, str]:
    ok, why = consistency_v3(coll, inventory, crane_ids, ambient, noise, k)
    if not ok:
        return ok, why
    s_l, s_t, s_load = noise.get("level_cm", 0.0) / 100.0, noise.get("temp_c", 0.0), noise.get("load_t", 0.0)
    for p in ("A", "B"):
        r = coll["polls"][p]["registers"]
        t1, hh = r[mb.IR_T1_CM] / 100.0, r[mb.IR_HH_CM] / 100.0
        margin = 0.05 + k * s_l
        if r[mb.IR_PUMP_ENABLE] == 1 and t1 > SP_HI_M + margin and r[mb.IR_PUMP_ON] == 0 and r[mb.IR_VALVE_OUT] == 1:
            return False, f"CONTROL_PUMP:{p}"
        if t1 >= hh + margin and r[mb.IR_VALVE_IN] == 1:
            return False, f"CONTROL_INTERLOCK:{p}"
        if r[mb.IR_PUMP_ON] == 1 and t1 < SP_LO_M - margin:
            return False, f"CONTROL_PUMP_LOW:{p}"
        for cid, body in coll["polls"][p]["reefers"].items():
            if body.get("power") and not body.get("compressor") and body["temp_c"] > body["setpoint_c"] + 0.3 + k * s_t:
                return False, f"CONTROL_REEFER:{p}:{cid}"
            if body.get("compressor") and body["temp_c"] < body["setpoint_c"] - 0.3 - k * s_t:
                return False, f"CONTROL_REEFER_COOLING:{p}:{cid}"
        for cid in crane_ids:
            c = coll["polls"][p]["cranes"][cid]
            if c["HoistSpeed_mps"] != 0.0 and c["Load_t"] > c["OverloadLimit_t"] + 0.5 + k * s_load:
                return False, f"CONTROL_CRANE:{p}:{cid}"
    return True, "ADMITTED"
