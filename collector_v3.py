"""Stage 3 collection of every condition through real Modbus, MQTT and OPC UA endpoints."""
from __future__ import annotations

import faults_v3
import opcua_crane
from collector import read_registers


def golden_of(sim) -> dict:
    """Golden values as the operator knew them at the pre-action moment. The cargo manifest is the
    configuration's, because any planned cargo change happens after the response."""
    with sim.lock:
        g = dict(sim.process.golden)
    g["setpoints"] = dict(sim.cfg["reefers"])
    return g


def collect_conditions(sim, state, obs, snap: dict, stale: dict, place: dict, run_tag: str) -> dict:
    crane_ids = [c.crane_id for c in sim.process.cranes]
    golden = golden_of(sim)
    fault_server = opcua_crane.FaultServer(sim.ports["opcua_proxy"], crane_ids) if crane_ids else None
    out = {}
    try:
        for cond in faults_v3.CONDITIONS_V3:
            polls = {}
            for poll in ("A", "B"):
                served = faults_v3.transform(cond, poll, snap, stale, place, golden)
                state.serve(served["registers"])
                regs = read_registers(sim.ports["proxy"])
                reefers = obs.gather(f"{run_tag}-v3-{cond}-{poll}", served["reefers"])
                cranes = None
                if fault_server is not None:
                    fault_server.serve(served["cranes"])
                    cranes = opcua_crane.read_cranes(sim.ports["opcua_proxy"], crane_ids,
                                                     atomic=bool(sim.cfg.get("crane_atomic_io")))
                polls[poll] = {"registers": regs, "reefers": reefers, "cranes": cranes}
            state.serve(None)
            out[cond] = {"polls": polls, "window": {p: snap[p]["window"] for p in ("A", "B")}}
    finally:
        if fault_server is not None:
            fault_server.stop()
    return out
