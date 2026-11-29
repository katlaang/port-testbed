"""Telemetry faults, served from real snapshots.

At the pre-action moment the runner takes two real collections (A, then B one minute of
process time later) straight from the PLC and the reefer gateway. Every condition except
replay is then served from those same two collections, so conditions differ only in the
injected fault (the snapshot-matched design adopted after an earlier study found that
sequential collection confounds faults with elapsed time). Replay serves two real
collections taken just before the incident, because being out of date is what replay means.

Faults reach the collector through real protocol endpoints: a Modbus TCP proxy that answers
register reads, and an MQTT relay that republishes reefer reports.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
import socketserver
import struct
import threading

import modbus_plc as mb

CONDITIONS = ("clean", "timeout_one", "map_change", "replay", "misattributed", "spoofed")
LOUD = ("timeout_one", "map_change")
SILENT = ("replay", "misattributed", "spoofed")
OBS_TOPIC = "port/reefer/obs"


def placement(seed: int, configuration_id: str, repeat: int, reefer_ids: list[str]) -> dict:
    """Seeded, outcome-blind choice of the reefers a fault touches in one episode."""
    h = hashlib.sha256(f"{seed}|{configuration_id}|{repeat}".encode()).digest()
    rng = random.Random(int.from_bytes(h[:8], "big"))
    ids = sorted(reefer_ids)
    silent = rng.choice(ids)
    src, dst = rng.sample(ids, 2)
    spoof = rng.choice(ids)
    return {"timeout_reefer": silent, "misattributed_source": src, "misattributed_slot": dst, "spoofed_reefer": spoof}


def transform(condition: str, poll: str, snap: dict, stale: dict, place: dict) -> dict:
    """Return the (registers, reefer reports) the collector receives for one poll ("A" or "B")."""
    if condition == "replay":
        return copy.deepcopy(stale[poll])
    regs = list(snap[poll]["registers"])
    reefers = copy.deepcopy(snap[poll]["reefers"])
    if condition == "timeout_one":
        reefers.pop(place["timeout_reefer"], None)
    elif condition == "map_change":
        regs[mb.IR_MAP_VERSION] = 2
        for i in (mb.IR_T1_CM, mb.IR_T2_CM):
            regs[i] = min(65535, regs[i] * 10)          # levels now reported in millimetres
        for body in reefers.values():
            body["schema"] = "reefer_v2"
            body["temp_dc"] = int(round(body.pop("temp_c") * 10))
            body["setpoint_dc"] = int(round(body.pop("setpoint_c") * 10))
    elif condition == "misattributed":
        regs[mb.IR_T1_CM], regs[mb.IR_T2_CM] = regs[mb.IR_T2_CM], regs[mb.IR_T1_CM]   # register offset error
        src, dst = place["misattributed_source"], place["misattributed_slot"]
        if src in reefers and dst in reefers:
            a, b = reefers[src], reefers[dst]
            reefers[dst] = {**a, "container_id": dst}
            reefers[src] = {**b, "container_id": src}
    elif condition == "spoofed":
        if poll == "B":
            regs[mb.IR_T1_CM] = snap["A"]["registers"][mb.IR_T1_CM]          # level frozen while flows move
            r = place["spoofed_reefer"]
            if r in reefers:
                reefers[r]["temp_c"] = round(snap["A"]["reefers"][r]["temp_c"] + 12.0, 2)   # impossible jump
    elif condition != "clean":
        raise ValueError("Unregistered condition " + condition)
    return {"registers": regs, "reefers": reefers}


class FaultState:
    def __init__(self):
        self.lock = threading.Lock()
        self.registers: list[int] | None = None

    def serve(self, registers: list[int] | None):
        with self.lock:
            self.registers = registers


def start_modbus_proxy(state: FaultState, port: int) -> socketserver.ThreadingTCPServer:
    """Modbus TCP endpoint that answers input-register reads from the served image.
    With no image (None) it does not answer, so the client times out."""

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            while True:
                try:
                    got = mb.read_frame(self.request)
                except OSError:
                    return
                if got is None:
                    return
                header, pdu = got
                with state.lock:
                    regs = state.registers
                if regs is None:
                    continue
                fc = pdu[0]
                if fc == 4:
                    addr, count = struct.unpack(">HH", pdu[1:5])
                    if addr + count > len(regs):
                        resp = struct.pack(">BB", fc | 0x80, 2)
                    else:
                        resp = struct.pack(">BB", fc, 2 * count) + struct.pack(f">{count}H", *regs[addr:addr + count])
                else:
                    resp = struct.pack(">BB", fc | 0x80, 1)
                self.request.sendall(mb.frame(header, resp))

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def relay_publish(client, poll_tag: str, reefers: dict) -> None:
    """Republish one poll's reefer reports on the observation topic."""
    for cid, body in reefers.items():
        client.publish(f"{OBS_TOPIC}/{poll_tag}/{cid}", json.dumps(body), qos=1)
