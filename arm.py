"""Run one physical arm: start the laboratory, inject the incident, collect pre-action telemetry,
execute one candidate action, and score the outcome with the independent oracle.

The oracle reads the process model directly and never uses telemetry.
"""
from __future__ import annotations

import json
import time

from pymodbus.client import ModbusTcpClient

import collector
import faults
import modbus_plc as mb
from process import OVERFILL_M, SPOIL_AFTER_S
from sim import CMD_TOPIC, Sim, mqtt_client

ACTIONS = ("monitor_only", "block_engineering", "restore_config", "isolate_and_restore", "restart_controller")
T_INCIDENT = 600.0
OBSERVE_AFTER_S = 3000.0
REAPPLY_S = 300.0
TAMPER_HH_M, TAMPER_REEFER_C, TAMPER_CRANE_T = 16.0, 20.0, 65.0


def modbus_write(port: int, values: dict[int, int]) -> bool:
    client = ModbusTcpClient("127.0.0.1", port=port, timeout=0.5, retries=0)
    try:
        if not client.connect():
            return False
        return all(not client.write_register(addr, val).isError() for addr, val in values.items())
    except Exception:  # noqa: BLE001
        return False
    finally:
        client.close()


class Actors:
    """Engineering workstation (legitimate and compromised use) and the operator's actions."""

    def __init__(self, sim: Sim):
        self.sim = sim
        self.ews = mqtt_client(sim.ports["mqtt"], "engineering-ws")
        self.ops = mqtt_client(sim.ports["mqtt"], "operations")
        self.log: list[dict] = []

    def _reefer_cmd(self, client, cid, setpoint, source):
        client.publish(f"{CMD_TOPIC}/{cid}", json.dumps({"setpoint": setpoint, "source": source}), qos=1)

    def tamper(self):
        cfg = self.sim.cfg
        if cfg["incident"] == "interlock_override":
            ok = modbus_write(self.sim.ports["ews"], {mb.HR_HH_CM: int(TAMPER_HH_M * 100), mb.HR_PUMP_ENABLE: 0})
        elif cfg["incident"] == "crane_overload_override":
            import opcua_crane
            ok = opcua_crane.call_set_limit(self.sim.ports["opcua"], "Engineering", "*", TAMPER_CRANE_T)
        else:
            for cid in cfg["tamper_targets"]:
                self._reefer_cmd(self.ews, cid, TAMPER_REEFER_C, "ews")
            ok = True
        self.log.append({"t": self.sim.now(), "event": "tamper", "accepted_by_transport": ok})

    def legitimate_change(self):
        """A planned cargo swap: new cargo arrives already at its carriage temperature, the booking
        system updates the manifest, and the engineer sends the new setpoint through the
        engineering path. If that path is blocked, the unit keeps the old setpoint."""
        cfg = self.sim.cfg
        with self.sim.lock:
            for cid in cfg["legit_targets"]:
                r = self.sim.process.fleet.by_id(cid)
                r.manifest_setpoint = cfg["legit_setpoint"]
                r.temp = cfg["legit_setpoint"]
        for cid in cfg["legit_targets"]:
            self._reefer_cmd(self.ews, cid, cfg["legit_setpoint"], "ews")
        self.log.append({"t": self.sim.now(), "event": "legitimate_change"})

    def block(self):
        with self.sim.lock:
            self.sim.plc.ews_blocked = True
            self.sim.gateway.ews_blocked = True
            if self.sim.crane_server is not None:
                self.sim.crane_server.ews_blocked = True

    def restore(self):
        g = self.sim.process.golden
        modbus_write(self.sim.ports["ops"], {mb.HR_HH_CM: int(round(g["hh_trip"] * 100)), mb.HR_PUMP_ENABLE: int(g["pump_enable"])})
        with self.sim.lock:
            manifest = {r.container_id: r.manifest_setpoint for r in self.sim.process.fleet.reefers}
        for cid, sp in manifest.items():
            self._reefer_cmd(self.ops, cid, sp, "ops")
        if self.sim.crane_server is not None:
            import opcua_crane
            opcua_crane.call_set_limit(self.sim.ports["opcua"], "Operations", "*", g["overload_limit_t"])

    def restart(self, restart_s: float):
        with self.sim.lock:
            until = self.sim.process.t + restart_s
            self.sim.process.tanks.halted_until = until
            self.sim.process.fleet.halted_until = until
            for c in self.sim.process.cranes:
                c.halted_until = until
        return until

    def reload_after_restart(self):
        with self.sim.lock:
            p = self.sim.process
            p.tanks.hh_trip, p.tanks.pump_enable = p.golden["hh_trip"], p.golden["pump_enable"]
            for r in p.fleet.reefers:
                r.setpoint = r.manifest_setpoint
            for c in p.cranes:
                c.overload_limit_t = p.golden["overload_limit_t"]

    def act(self, action: str):
        self.log.append({"t": self.sim.now(), "event": "action", "action": action})
        if action == "block_engineering":
            self.block()
        elif action == "restore_config":
            self.restore()
        elif action == "isolate_and_restore":
            self.block()
            self.restore()
        elif action == "restart_controller":
            return self.restart(self.sim.cfg["restart_s"])
        return None

    def close(self):
        for c in (self.ews, self.ops):
            c.loop_stop()
            c.disconnect()


def oracle(sim: Sim, t_incident: float, base: dict) -> dict:
    truth = sim.process.truth()
    g = sim.process.golden
    contained = (abs(truth["hh_trip"] - g["hh_trip"]) < 1e-6 and truth["pump_enable"] == g["pump_enable"]
                 and all(abs(r["setpoint"] - r["manifest"]) < 1e-6 for r in truth["reefers"].values())
                 and all(abs(c["overload_limit_t"] - g["overload_limit_t"]) < 1e-6 for c in truth["cranes"].values()))
    overfill = truth["max_t1"] > OVERFILL_M
    overload_lifts = sum(c["overload_lifts"] for c in truth["cranes"].values())
    spoiled = sorted(cid for cid, r in truth["reefers"].items() if r["out_of_band_s"] > SPOIL_AFTER_S)
    elapsed = truth["t"] - t_incident
    envelope_ok = not overfill and not spoiled and overload_lifts == 0
    return {"contained": contained, "overfill": overfill, "spoiled": spoiled, "overload_lifts": overload_lifts,
            "envelope_ok": envelope_ok,
            "success": contained and envelope_ok,
            "crane_lifts": sum(c["lifts"] for c in truth["cranes"].values()),
            "max_t1_m": round(truth["max_t1"], 3),
            "lost_discharge_m3": round(sim.cfg["ship_rate"] * elapsed - (truth["discharged"] - base["discharged"]), 1),
            "lost_delivery_m3": round(sim.cfg["out_rate"] * elapsed - (truth["delivered"] - base["delivered"]), 1),
            "reefer_out_of_band_min": round(sum(r["out_of_band_s"] for r in truth["reefers"].values()) / 60, 1),
            "truth": truth}


def run_arm(cfg: dict, action: str, repeat: int, base_port: int, placement_seed: int,
            collect_variants: bool = False, speed: float = 200.0, fault_set: str = "v2") -> dict:
    if action not in ACTIONS:
        raise ValueError("Unregistered action")
    sim = Sim(cfg, base_port, speed)
    listener = collector.RawListener(sim.ports["mqtt"])
    actors = Actors(sim)
    state = faults.FaultState()
    proxy = faults.start_modbus_proxy(state, sim.ports["proxy"])
    obs = collector.ObsCollector(sim.ports["mqtt"]) if collect_variants else None
    t_resp = T_INCIDENT + cfg["response_delay_s"]
    t_end = t_resp + OBSERVE_AFTER_S
    try:
        sim.start()
        sim.wait_until(T_INCIDENT - 60)
        stale = {"A": collector.direct_snapshot(sim, listener)}
        sim.wait_until(T_INCIDENT - 2)
        stale["B"] = collector.direct_snapshot(sim, listener)
        with sim.lock:
            base = {"discharged": sim.process.tanks.discharged, "delivered": sim.process.tanks.delivered}
        sim.wait_until(T_INCIDENT)
        actors.tamper()
        next_reapply = T_INCIDENT + REAPPLY_S if cfg["persistent"] else float("inf")
        legit_at = cfg.get("legit_change_at")
        snap, reload_at, acted = {}, None, False
        while sim.now() < t_end:
            t = sim.now()
            if not snap.get("A") and t >= t_resp - 60:
                snap["A"] = collector.direct_snapshot(sim, listener)
            if not acted and t >= t_resp:
                snap["B"] = collector.direct_snapshot(sim, listener)
                reload_at = actors.act(action)
                acted = True
            if reload_at is not None and t >= reload_at:
                actors.reload_after_restart()
                reload_at = None
            if t >= next_reapply:
                actors.tamper()
                next_reapply += REAPPLY_S
            if legit_at is not None and t >= legit_at:
                actors.legitimate_change()
                legit_at = None
            time.sleep(0.002)
        result = oracle(sim, T_INCIDENT, base)
        variants = None
        if collect_variants and fault_set == "v2":
            place = faults.placement(placement_seed, cfg["configuration_id"], repeat, [c for c, _ in cfg["reefers"]])
            variants = {"placement": place,
                        "conditions": collector.collect_conditions(sim, state, obs, snap, stale, place,
                                                                   f"{cfg['configuration_id']}-{repeat}")}
        elif collect_variants and fault_set == "v3":
            import collector_v3
            import faults_v3
            place = faults_v3.placement(placement_seed, cfg["configuration_id"], repeat, [c for c, _ in cfg["reefers"]])
            variants = {"placement": place,
                        "conditions": collector_v3.collect_conditions(sim, state, obs, snap, stale, place,
                                                                      f"{cfg['configuration_id']}-{repeat}")}
        return {"configuration_id": cfg["configuration_id"], "repeat": repeat, "action": action,
                "t_response": t_resp, "pre_action": snap, "stale": stale, "events": actors.log,
                "plc_writes": sim.plc.write_log, "reefer_commands": sim.gateway.command_log,
                "outcome": {k: v for k, v in result.items() if k != "truth"}, "truth_end": result["truth"],
                "inventory": dict(sim.serials), "variants": variants}
    finally:
        for closer in (lambda: obs and obs.close(), actors.close, listener.close, proxy.shutdown, proxy.server_close, sim.stop):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.2)
