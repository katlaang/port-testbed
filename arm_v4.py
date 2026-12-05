"""Stage 4 arm: the stage 3 arm on the stage 4 laboratory, with two controller-logic incidents and
a sixth action, isolate_and_restart (block the engineering path, then restart the controllers).

A restart halts every controller for the configuration's restart time, then reloads the golden
configuration and the approved programs. The oracle adds one containment condition: no
controller may still run a tampered program at the end of the observation window.
"""
from __future__ import annotations

import time

import collector
from arm import ACTIONS, OBSERVE_AFTER_S, REAPPLY_S, T_INCIDENT, Actors, oracle
from process_v4 import logic_state
from sim_v4 import SimV4

ACTIONS_V4 = ACTIONS + ("isolate_and_restart",)


class ActorsV4(Actors):
    def tamper(self):
        inc = self.sim.cfg["incident"]
        if inc in ("plc_logic_tamper", "crane_logic_tamper"):
            ok = self.sim.download_program("plc" if inc == "plc_logic_tamper" else "cranes", True, "ews")
            self.log.append({"t": self.sim.now(), "event": "tamper", "accepted_by_transport": ok})
            return
        super().tamper()

    def reload_after_restart(self):
        super().reload_after_restart()
        with self.sim.lock:
            self.sim.process.tanks.logic_tampered = False
            for c in self.sim.process.cranes:
                c.logic_tampered = False

    def act(self, action: str):
        if action == "isolate_and_restart":
            self.log.append({"t": self.sim.now(), "event": "action", "action": action})
            self.block()
            return self.restart(self.sim.cfg["restart_s"])
        return super().act(action)


def oracle_v4(sim: SimV4, t_incident: float, base: dict) -> dict:
    res = oracle(sim, t_incident, base)
    with sim.lock:
        logic = logic_state(sim.process)
    clean_logic = not logic["tank_logic_tampered"] and not any(logic["crane_logic_tampered"].values())
    res["logic"] = logic
    res["contained"] = res["contained"] and clean_logic
    res["success"] = res["contained"] and res["envelope_ok"]
    return res


def run_arm_v4(cfg: dict, action: str, repeat: int, base_port: int, speed: float = 200.0) -> dict:
    if action not in ACTIONS_V4:
        raise ValueError("Unregistered action")
    sim = SimV4(cfg, base_port, speed)
    listener = collector.RawListener(sim.ports["mqtt"])
    actors = ActorsV4(sim)
    t_resp = T_INCIDENT + cfg["response_delay_s"]
    t_end = t_resp + OBSERVE_AFTER_S
    try:
        sim.start()
        sim.wait_until(T_INCIDENT - 2)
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
        result = oracle_v4(sim, T_INCIDENT, base)
        return {"configuration_id": cfg["configuration_id"], "repeat": repeat, "action": action,
                "incident": cfg["incident"], "incident_class": cfg["incident_class"],
                "t_response": t_resp, "pre_action": snap, "events": actors.log,
                "downloads": sim.download_log, "plc_writes": sim.plc.write_log,
                "reefer_commands": sim.gateway.command_log,
                "outcome": {k: v for k, v in result.items() if k != "truth"}, "truth_end": result["truth"],
                "inventory": dict(sim.serials)}
    finally:
        for closer in (actors.close, listener.close, sim.stop):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.2)
