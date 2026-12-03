"""Telemetry collection: direct real snapshots, and per-condition collection through the fault
proxy and relay, using the standard pymodbus client and an MQTT subscriber."""
from __future__ import annotations

import json
import threading
import time

from pymodbus.client import ModbusTcpClient

import faults
import modbus_plc as mb
from sim import RAW_TOPIC, mqtt_client

CLIENT_TIMEOUT_S = 0.5


def read_registers(port: int) -> list[int] | None:
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=CLIENT_TIMEOUT_S, retries=0)
    try:
        if not client.connect():
            return None
        rr = client.read_input_registers(0, count=mb.IR_COUNT)
        return None if rr.isError() else list(rr.registers)
    except Exception:  # noqa: BLE001 - any transport failure means the source is missing
        return None
    finally:
        client.close()


class RawListener:
    """Keeps the latest raw report from every container, as a historian would."""

    def __init__(self, port: int):
        self.latest: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.client = mqtt_client(port, "historian-raw")
        self.client.on_message = self._on
        self.client.subscribe(RAW_TOPIC + "/#")

    def _on(self, _c, _u, msg):
        try:
            body = json.loads(msg.payload)
        except ValueError:
            return
        with self.lock:
            self.latest[msg.topic.rsplit("/", 1)[1]] = body

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.latest))

    def close(self):
        self.client.loop_stop()
        self.client.disconnect()


def direct_snapshot(sim, listener: RawListener) -> dict:
    """One real collection straight from the PLC operations port and the latest reefer reports."""
    start = sim.now()
    regs = read_registers(sim.ports["ops"])
    reefers = listener.snapshot()
    snap = {"registers": regs, "reefers": reefers}
    if sim.process.cranes:
        import opcua_crane
        snap["cranes"] = opcua_crane.read_cranes(sim.ports["opcua"], [c.crane_id for c in sim.process.cranes],
                                                 atomic=bool(sim.cfg.get("crane_atomic_io")))
    snap["window"] = [start, sim.now()]
    return snap


class ObsCollector:
    """Receives reefer reports republished by the fault relay."""

    def __init__(self, port: int):
        self.got: dict[str, dict[str, dict]] = {}
        self.lock = threading.Lock()
        self.client = mqtt_client(port, "collector-obs")
        self.client.on_message = self._on
        self.client.subscribe(faults.OBS_TOPIC + "/#", qos=1)
        self.relay = mqtt_client(port, "fault-relay")
        time.sleep(0.2)

    def _on(self, _c, _u, msg):
        _, _, _, tag, cid = msg.topic.split("/", 4)
        try:
            body = json.loads(msg.payload)
        except ValueError:
            return
        with self.lock:
            self.got.setdefault(tag, {})[cid] = body

    def gather(self, tag: str, reefers: dict, settle_s: float = 1.5) -> dict:
        faults.relay_publish(self.relay, tag, reefers)
        end = time.monotonic() + settle_s
        while time.monotonic() < end:
            with self.lock:
                if len(self.got.get(tag, {})) >= len(reefers):
                    break
            time.sleep(0.02)
        with self.lock:
            return dict(self.got.get(tag, {}))

    def close(self):
        for c in (self.client, self.relay):
            c.loop_stop()
            c.disconnect()


def collect_conditions(sim, state: faults.FaultState, obs: ObsCollector, snap: dict, stale: dict,
                       place: dict, run_tag: str) -> dict:
    """Collect both polls of every condition through the real proxy and relay endpoints."""
    out = {}
    for cond in faults.CONDITIONS:
        polls = {}
        for poll in ("A", "B"):
            served = faults.transform(cond, poll, snap, stale, place)
            state.serve(served["registers"])
            regs = read_registers(sim.ports["proxy"])
            reefers = obs.gather(f"{run_tag}-{cond}-{poll}", served["reefers"])
            polls[poll] = {"registers": regs, "reefers": reefers}
        state.serve(None)
        # Freshness is always judged against the pre-action collection the collector believes it made.
        window = {p: snap[p]["window"] for p in ("A", "B")}
        out[cond] = {"polls": polls, "window": window}
    return out
