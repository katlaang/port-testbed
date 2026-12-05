"""Stage 5 arm: the stage 4 arm with a false alarm in place of an incident. At 600 s nothing is
tampered with; the operator still answers the alert at the response time with one of the six
stage 4 actions, and the stage 4 oracle scores the outcome."""
from __future__ import annotations

import time

import collector
from arm import OBSERVE_AFTER_S, T_INCIDENT
from arm_v4 import ACTIONS_V4, ActorsV4, oracle_v4
from sim_v4 import SimV4


class ActorsV5(ActorsV4):
    def tamper(self):
        if self.sim.cfg["incident"] == "false_alarm":
            self.log.append({"t": self.sim.now(), "event": "false_alarm"})
            return
        super().tamper()


def run_arm_v5(cfg: dict, action: str, repeat: int, base_port: int, speed: float = 200.0) -> dict:
    if action not in ACTIONS_V4:
        raise ValueError("Unregistered action")
    if cfg["incident"] != "false_alarm" or cfg["persistent"]:
        raise ValueError("Stage 5 arms are false alarms only")
    sim = SimV4(cfg, base_port, speed)
    listener = collector.RawListener(sim.ports["mqtt"])
    actors = ActorsV5(sim)
    t_resp = T_INCIDENT + cfg["response_delay_s"]
    t_end = t_resp + OBSERVE_AFTER_S
    try:
        sim.start()
        sim.wait_until(T_INCIDENT - 2)
        with sim.lock:
            base = {"discharged": sim.process.tanks.discharged, "delivered": sim.process.tanks.delivered}
        sim.wait_until(T_INCIDENT)
        actors.tamper()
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
