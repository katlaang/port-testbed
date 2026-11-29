"""Stage 3 telemetry faults: one crude fault (as in stage 2) and four physics-consistent faults
that keep every reading well formed, fresh and consistent with the physical models.

Snapshot-matched design as in stage 2: every condition except fresh replay is served from the
same two real pre-action collections (A and B); fresh replay serves the two pre-incident
collections with their clocks, timestamps and counters rewritten to the pre-action ones.

  clean             unchanged
  spoofed           crude: T1 level frozen while flows move; one reefer jumps 12 C; one crane
                    reports hoisting a load with idle motor current
  replay_fresh      pre-incident values, with current clocks, timestamps and counters
  offset_bias       constant offsets: T1 level -1.5 m, every reefer -3 C, crane loads -8 t with
                    motor current recomputed to match
  config_mask       configuration read-backs show golden values (trip level, pump enable, reefer
                    setpoints, crane overload limits); measurements are true
  consistent_spoof  a consistent nominal picture: config masked, tank levels frozen with all three
                    flows equal, every reefer at its manifest temperature, crane loads capped at
                    35 t with current recomputed
"""
from __future__ import annotations

import copy
import hashlib
import random

import modbus_plc as mb
from process import CRANE_I0_A, CRANE_K_A

CONDITIONS_V3 = ("clean", "spoofed", "replay_fresh", "offset_bias", "config_mask", "consistent_spoof")
PHYSICS_CONSISTENT = ("replay_fresh", "offset_bias", "config_mask", "consistent_spoof")


def placement(seed: int, configuration_id: str, repeat: int, reefer_ids: list[str]) -> dict:
    h = hashlib.sha256(f"{seed}|{configuration_id}|{repeat}|v3".encode()).digest()
    rng = random.Random(int.from_bytes(h[:8], "big"))
    return {"spoofed_reefer": rng.choice(sorted(reefer_ids)), "spoofed_crane": rng.choice(["STS1", "STS2"])}


def _current(load, speed):
    return CRANE_I0_A + CRANE_K_A * load * abs(speed)


def _mask_config(regs, reefers, cranes, golden):
    regs[mb.IR_HH_CM] = int(round(golden["hh_trip"] * 100))
    regs[mb.IR_PUMP_ENABLE] = int(golden["pump_enable"])
    for cid, body in reefers.items():
        if cid in golden["setpoints"]:
            body["setpoint_c"] = golden["setpoints"][cid]
    for body in (cranes or {}).values():
        body["OverloadLimit_t"] = golden["overload_limit_t"]


def transform(condition: str, poll: str, snap: dict, stale: dict, place: dict, golden: dict) -> dict:
    if condition not in CONDITIONS_V3:
        raise ValueError("Unregistered condition " + condition)
    src = stale if condition == "replay_fresh" else snap
    regs = list(src[poll]["registers"]) if src[poll]["registers"] is not None else None
    reefers = copy.deepcopy(src[poll]["reefers"])
    cranes = copy.deepcopy(src[poll].get("cranes"))
    cur = snap[poll]
    if condition == "replay_fresh":
        # Old values, made to look current: clock, scan counter, report timestamps, sequence numbers.
        if regs is not None and cur["registers"] is not None:
            for i in (mb.IR_SCAN, mb.IR_CLOCK_HI, mb.IR_CLOCK_LO):
                regs[i] = cur["registers"][i]
        for cid, body in reefers.items():
            if cid in cur["reefers"]:
                body["ts"], body["seq"] = cur["reefers"][cid]["ts"], cur["reefers"][cid]["seq"]
        for cid, body in (cranes or {}).items():
            if cur.get("cranes") and cid in cur["cranes"]:
                body["ts"] = cur["cranes"][cid]["ts"]
                body["LiftCount"], body["RejectedCount"] = cur["cranes"][cid]["LiftCount"], cur["cranes"][cid]["RejectedCount"]
    elif condition == "spoofed":
        if poll == "B":
            regs[mb.IR_T1_CM] = snap["A"]["registers"][mb.IR_T1_CM]
            r = place["spoofed_reefer"]
            if r in reefers:
                reefers[r]["temp_c"] = round(snap["A"]["reefers"][r]["temp_c"] + 12.0, 2)
            c = place["spoofed_crane"]
            if cranes and c in cranes:
                cranes[c]["Load_t"] = max(cranes[c]["Load_t"], 20.0)
                cranes[c]["HoistSpeed_mps"] = 1.0
                cranes[c]["MotorCurrent_A"] = CRANE_I0_A
    elif condition == "offset_bias":
        regs[mb.IR_T1_CM] = max(0, regs[mb.IR_T1_CM] - 150)
        for body in reefers.values():
            body["temp_c"] = round(body["temp_c"] - 3.0, 2)
        for body in (cranes or {}).values():
            new = max(0.0, body["Load_t"] - 8.0)
            body["MotorCurrent_A"] = body["MotorCurrent_A"] - CRANE_K_A * (body["Load_t"] - new) * abs(body["HoistSpeed_mps"])
            body["Load_t"] = new
    elif condition == "config_mask":
        _mask_config(regs, reefers, cranes, golden)
    elif condition == "consistent_spoof":
        _mask_config(regs, reefers, cranes, golden)
        a = snap["A"]["registers"]
        regs[mb.IR_T1_CM], regs[mb.IR_T2_CM] = a[mb.IR_T1_CM], a[mb.IR_T2_CM]
        q = regs[mb.IR_QIN]
        regs[mb.IR_QPUMP] = regs[mb.IR_QOUT] = q
        regs[mb.IR_PUMP_ON] = 1 if q > 0 else 0
        for cid, body in reefers.items():
            if cid in golden["setpoints"]:
                body["temp_c"] = golden["setpoints"][cid]
                body["compressor"] = False
        for body in (cranes or {}).values():
            new = min(body["Load_t"], 35.0)
            body["MotorCurrent_A"] = _current(new, body["HoistSpeed_mps"]) if body["MotorCurrent_A"] > 0 else 0.0
            body["Load_t"] = new
    return {"registers": regs, "reefers": reefers, "cranes": cranes}
