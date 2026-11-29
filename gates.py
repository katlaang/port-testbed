"""Two integrity gates for one collection (two polls, A then B).

Syntactic gate: what a conventional collector can check. Every source present, expected map
version and schema, values in physical range, distinct identities, and fresh against the
collection window (PLC clock and scan counter; reefer report timestamps).

Consistency gate: the syntactic gate plus cross-checks against physical laws and the asset
inventory. Tank levels must follow reported flows (mass balance); reefer temperatures must
change no faster than the thermal model allows; each reefer's unit serial must match the
inventory record for its container.
"""
from __future__ import annotations

import modbus_plc as mb
from process import T1_AREA, T2_AREA, TANK_HEIGHT, TAU_COOL_S, TAU_WARM_S
from sim import REEFER_PERIOD

SKEW_S = 10.0          # process-time allowance for clock skew
LEVEL_TOL_M = 0.03     # level quantization (1 cm) plus timing slack
TEMP_TOL_C = 0.5


def _clock(regs):
    return (regs[mb.IR_CLOCK_HI] << 16) | regs[mb.IR_CLOCK_LO]


def syntactic(coll: dict, inventory: dict) -> tuple[bool, str]:
    polls, window = coll["polls"], coll["window"]
    for p in ("A", "B"):
        regs, reefers = polls[p]["registers"], polls[p]["reefers"]
        lo, hi = window[p]
        if regs is None or len(regs) != mb.IR_COUNT:
            return False, f"PLC_MISSING:{p}"
        if regs[mb.IR_MAP_VERSION] != mb.MAP_VERSION:
            return False, f"PLC_MAP_VERSION:{p}"
        if max(regs[mb.IR_T1_CM], regs[mb.IR_T2_CM]) > TANK_HEIGHT * 100:
            return False, f"PLC_RANGE:{p}"
        if any(regs[i] not in (0, 1) for i in (mb.IR_VALVE_IN, mb.IR_PUMP_ON, mb.IR_VALVE_OUT, mb.IR_PUMP_ENABLE)):
            return False, f"PLC_RANGE:{p}"
        if not lo - SKEW_S <= _clock(regs) <= hi + SKEW_S:
            return False, f"PLC_NOT_FRESH:{p}"
        if set(reefers) != set(inventory):
            return False, f"REEFER_MISSING:{p}"
        for cid, body in reefers.items():
            if body.get("schema") != "reefer_v1" or body.get("container_id") != cid:
                return False, f"REEFER_SCHEMA:{p}:{cid}"
            if not all(isinstance(body.get(k), (int, float)) for k in ("temp_c", "setpoint_c", "ts")):
                return False, f"REEFER_SCHEMA:{p}:{cid}"
            if not lo - REEFER_PERIOD - SKEW_S <= body["ts"] <= hi + SKEW_S:
                return False, f"REEFER_NOT_FRESH:{p}:{cid}"
    if polls["A"]["registers"][mb.IR_SCAN] == polls["B"]["registers"][mb.IR_SCAN]:
        return False, "PLC_SCAN_STALLED"
    return True, "ADMITTED"


def _balance_ok(level_a, level_b, net_a, net_b, dt, area) -> bool:
    lo, hi = sorted((net_a * dt / area, net_b * dt / area))
    return lo - LEVEL_TOL_M <= (level_b - level_a) <= hi + LEVEL_TOL_M


def consistency(coll: dict, inventory: dict, ambient: float) -> tuple[bool, str]:
    ok, reason = syntactic(coll, inventory)
    if not ok:
        return ok, reason
    a, b = coll["polls"]["A"]["registers"], coll["polls"]["B"]["registers"]
    dt = _clock(b) - _clock(a)
    q = lambda r, i: r[i] / 1000.0  # noqa: E731
    if not _balance_ok(a[mb.IR_T1_CM] / 100, b[mb.IR_T1_CM] / 100, q(a, mb.IR_QIN) - q(a, mb.IR_QPUMP),
                       q(b, mb.IR_QIN) - q(b, mb.IR_QPUMP), dt, T1_AREA):
        return False, "MASS_BALANCE:T1"
    if not _balance_ok(a[mb.IR_T2_CM] / 100, b[mb.IR_T2_CM] / 100, q(a, mb.IR_QPUMP) - q(a, mb.IR_QOUT),
                       q(b, mb.IR_QPUMP) - q(b, mb.IR_QOUT), dt, T2_AREA):
        return False, "MASS_BALANCE:T2"
    ra, rb = coll["polls"]["A"]["reefers"], coll["polls"]["B"]["reefers"]
    for cid in inventory:
        if rb[cid].get("unit_serial") != inventory[cid] or ra[cid].get("unit_serial") != inventory[cid]:
            return False, f"INVENTORY_MISMATCH:{cid}"
        dts = rb[cid]["ts"] - ra[cid]["ts"]
        temp_a = ra[cid]["temp_c"]
        bound = (abs(ra[cid]["setpoint_c"] - temp_a) / TAU_COOL_S + abs(ambient - temp_a) / TAU_WARM_S) * max(dts, 0) + TEMP_TOL_C
        if abs(rb[cid]["temp_c"] - temp_a) > bound:
            return False, f"THERMAL_RATE:{cid}"
    return True, "ADMITTED"
