"""Excluded Stage 7 controller-logic containment mechanism smoke.

Demonstrates whether *simulated* program re-tamper can be blocked after
operator-triggered isolation and controller reload. It does NOT test learned
detection, learned selection, autonomous recovery or real-plant safety.
"""
from __future__ import annotations

import json

from arm_v4 import ActorsV4
from plan_v4 import create_plan_v4
from process_v4 import logic_state
from sim_v4 import SimV4


def run(kind: str, base_port: int) -> dict:
    candidates=create_plan_v4(742193,70,"SMK7")
    cfg=next(c for c in candidates if c["incident"]==kind and "legit_change_at" in c)
    cfg["configuration_id"]="TS7-LOGIC-SMOKE-EXCLUDED-"+kind
    sim=SimV4(cfg, base_port, speed=200.0)
    actors=ActorsV4(sim)
    target="plc" if kind=="plc_logic_tamper" else "cranes"
    try:
        sim.start()
        sim.wait_until(600)
        initial=sim.download_program(target, True, "ews")
        if not initial:
            raise AssertionError("Laboratory injection was not applied")
        with sim.lock:
            initial_state=logic_state(sim.process)
        actor_state=(initial_state["tank_logic_tampered"] if target=="plc"
                     else any(initial_state["crane_logic_tampered"].values()))
        if not actor_state:
            raise AssertionError("Lab controller program did not enter tampered state")
        # This is a deliberate, supervisor-triggered *test harness* action.
        # No learned selector chooses it.
        actors.block()
        until=actors.restart(cfg["restart_s"])
        sim.wait_until(until+4)
        actors.reload_after_restart()
        after=sim.download_program(target,True,"ews")
        with sim.lock:
            final_state=logic_state(sim.process)
            ews=(sim.plc.ews_blocked,sim.gateway.ews_blocked,
                 sim.crane_server.ews_blocked)
            physical_time=sim.process.t
        assert after is False, "Re-tamper succeeded despite engineering isolation"
        assert ews==(True,True,True)
        assert not final_state["tank_logic_tampered"]
        assert not any(final_state["crane_logic_tampered"].values())
        return {"attack":kind, "lab_only":True,
                "initial_program_tamper_admitted":initial,
                "post_isolation_program_retamper_refused":not after,
                "controller_program_reloaded_to_registered_state":True,
                "engineer_paths_isolated":True,
                "simulated_time_s":physical_time,
                "not_an_automated_detection_or_policy_result":True}
    finally:
        actors.close()
        sim.stop()


if __name__=="__main__":
    samples=[run("plc_logic_tamper",31000),
             run("crane_logic_tamper",32000)]
    print(json.dumps({"status":"EXCLUDED_LOGIC_FEASIBILITY_ONLY",
                      "mechanisms":samples},sort_keys=True))
