"""Contract checks for the Stage 6B arm. Synthetic fixtures, not measured results.

Two of these are wiring checks that would otherwise only surface after a
1.6 hour campaign:

* `test_reapply_uses_the_configuration_interval` and
  `test_fixed_constant_is_not_reachable` assert that re-tampering follows each
  configuration's sampled 120 to 600 s interval and cannot silently inherit the
  fixed 300 s constant in `arm.py`.
* `test_misscoped_halts_only_the_peer` and
  `test_misscoped_leaves_the_tampered_logic_running` assert that the H4b
  negative control does what it claims: it halts the wrong controller and leaves
  the tampered one running.

`Actors6B` is built with `object.__new__` because its constructor opens MQTT
clients against a live broker, which a unit test has no business starting. Only
the fields the methods under test touch are populated.
"""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace

import stage6b_arm
from stage6b_arm import PEER, POLICIES_6B, Actors6B, cargo_outcome, reapply_schedule
from stage6b_governance import SCOPED_ACTIONS

T_INCIDENT = 600.0
GOLDEN = {"hh_trip": 13.5, "pump_enable": True, "overload_limit_t": 41.0}


def stub_sim(target="plc", restart_s=300, t=1000.0, tampered=("plc", "cranes")):
    tanks = SimpleNamespace(halted_until=-1.0, hh_trip=99.0, pump_enable=False,
                            logic_tampered="plc" in tampered)
    cranes = [SimpleNamespace(crane_id=f"STS{i}", halted_until=-1.0, overload_limit_t=99.0,
                              logic_tampered="cranes" in tampered) for i in (1, 2)]
    fleet = SimpleNamespace(halted_until=-1.0, reefers=[])
    process = SimpleNamespace(t=t, tanks=tanks, cranes=cranes, fleet=fleet, golden=dict(GOLDEN))
    # The scoped actions isolate before restarting, so the stub carries the three
    # engineering endpoints block() sets.
    return SimpleNamespace(lock=threading.RLock(), process=process, now=lambda: t,
                           plc=SimpleNamespace(ews_blocked=False),
                           gateway=SimpleNamespace(ews_blocked=False, command_log=[]),
                           crane_server=SimpleNamespace(ews_blocked=False),
                           cfg={"tamper_target": target, "restart_s": restart_s})


def actors_for(sim):
    a = object.__new__(Actors6B)
    a.sim = sim
    a.log = []
    a.scope_target = None
    return a


class ReapplySchedule(unittest.TestCase):
    def cfg(self, persistent=True, reapply_s=180.0):
        return {"persistent": persistent, "reapply_s": reapply_s}

    def test_reapply_uses_the_configuration_interval(self):
        for step in (120.0, 180.0, 337.0, 600.0):
            times = reapply_schedule(self.cfg(reapply_s=step), T_INCIDENT + 3 * step + 1)
            self.assertEqual(times, [T_INCIDENT + step, T_INCIDENT + 2 * step,
                                     T_INCIDENT + 3 * step], f"step {step}")

    def test_a_non_300_interval_does_not_produce_300_spacing(self):
        times = reapply_schedule(self.cfg(reapply_s=137.0), 2000.0)
        gaps = {round(b - a, 6) for a, b in zip(times, times[1:])}
        self.assertEqual(gaps, {137.0})
        self.assertNotIn(300.0, gaps)

    def test_non_persistent_is_never_re_tampered(self):
        self.assertEqual(reapply_schedule(self.cfg(persistent=False), 5000.0), [])

    def test_fixed_constant_is_not_reachable(self):
        self.assertFalse(hasattr(stage6b_arm, "REAPPLY_S"),
                         "stage6b_arm must not import arm.REAPPLY_S")

    def test_zero_or_negative_interval_is_rejected(self):
        for bad in (0.0, -1.0):
            with self.assertRaises(ValueError):
                reapply_schedule(self.cfg(reapply_s=bad), 5000.0)


class ScopedRestart(unittest.TestCase):
    def test_scoped_halts_only_the_tank(self):
        sim = stub_sim(target="plc")
        a = actors_for(sim)
        a.act("isolate_and_restart_scoped")
        self.assertEqual(a.scope_target, "plc")
        self.assertGreater(sim.process.tanks.halted_until, sim.process.t)
        self.assertEqual(sim.process.fleet.halted_until, -1.0)
        for c in sim.process.cranes:
            self.assertEqual(c.halted_until, -1.0)

    def test_scoped_halts_only_the_cranes(self):
        sim = stub_sim(target="cranes")
        a = actors_for(sim)
        a.act("isolate_and_restart_scoped")
        self.assertEqual(a.scope_target, "cranes")
        for c in sim.process.cranes:
            self.assertGreater(c.halted_until, sim.process.t)
        self.assertEqual(sim.process.tanks.halted_until, -1.0)
        self.assertEqual(sim.process.fleet.halted_until, -1.0)

    def test_a_scoped_restart_never_halts_the_reefer_fleet(self):
        """The refrigeration halt is the collateral H4a exists to remove."""
        for target in ("plc", "cranes"):
            sim = stub_sim(target=target)
            a = actors_for(sim)
            a.act("isolate_and_restart_scoped")
            self.assertEqual(sim.process.fleet.halted_until, -1.0, target)

    def test_misscoped_halts_only_the_peer(self):
        for target in ("plc", "cranes"):
            sim = stub_sim(target=target)
            a = actors_for(sim)
            a.act("isolate_and_restart_misscoped")
            self.assertEqual(a.scope_target, PEER[target])
            if target == "plc":
                self.assertEqual(sim.process.tanks.halted_until, -1.0)
                for c in sim.process.cranes:
                    self.assertGreater(c.halted_until, sim.process.t)
            else:
                self.assertGreater(sim.process.tanks.halted_until, sim.process.t)
                for c in sim.process.cranes:
                    self.assertEqual(c.halted_until, -1.0)

    def test_misscoped_leaves_the_tampered_logic_running(self):
        for target in ("plc", "cranes"):
            sim = stub_sim(target=target, tampered=(target,))
            a = actors_for(sim)
            a.act("isolate_and_restart_misscoped")
            a.reload_after_restart()
            still = (sim.process.tanks.logic_tampered if target == "plc"
                     else any(c.logic_tampered for c in sim.process.cranes))
            self.assertTrue(still, f"mis-scoping must leave {target} tampered")

    def test_scoped_reload_clears_only_the_target(self):
        sim = stub_sim(target="plc", tampered=("plc", "cranes"))
        a = actors_for(sim)
        a.act("isolate_and_restart_scoped")
        a.reload_after_restart()
        self.assertFalse(sim.process.tanks.logic_tampered)
        self.assertEqual(sim.process.tanks.hh_trip, GOLDEN["hh_trip"])
        self.assertTrue(all(c.logic_tampered for c in sim.process.cranes),
                        "a tank-scoped reload must not touch the cranes")

    def test_scope_target_is_none_for_unscoped_actions(self):
        sim = stub_sim()
        a = actors_for(sim)
        self.assertIsNone(a.scope_target)
        self.assertNotIn("isolate_and_restart", SCOPED_ACTIONS)

    def test_scoped_restart_rejects_an_unknown_target(self):
        a = actors_for(stub_sim())
        with self.assertRaises(ValueError):
            a.restart_scoped(300.0, "reefers")

    def test_both_scoped_actions_still_block_globally(self):
        """H4a scopes the reload, not the isolation. All three engineering
        endpoints must still be blocked, or re-tampering is not prevented."""
        for action in sorted(SCOPED_ACTIONS):
            sim = stub_sim()
            actors_for(sim).act(action)
            self.assertTrue(sim.plc.ews_blocked, action)
            self.assertTrue(sim.gateway.ews_blocked, action)
            self.assertTrue(sim.crane_server.ews_blocked, action)


class CargoOutcome(unittest.TestCase):
    def sim_with(self, log):
        sim = stub_sim()
        sim.gateway = SimpleNamespace(command_log=log)
        sim.process.fleet.reefers = [SimpleNamespace(container_id="R1", out_of_band_s=0.0),
                                     SimpleNamespace(container_id="R2", out_of_band_s=1200.0)]
        return sim

    def cfg(self):
        return {"legit_targets": ["R1", "R2"], "legit_setpoint": -18.0}

    def test_unscheduled_cargo_reports_no_state(self):
        out = cargo_outcome(self.sim_with([]), {"legit_targets": None})
        self.assertFalse(out["scheduled"])
        self.assertIsNone(out["completed"])

    def test_accepted_commands_complete(self):
        log = [{"container_id": c, "setpoint": -18.0, "source": "ews", "accepted": True, "t": 1.0}
               for c in ("R1", "R2")]
        out = cargo_outcome(self.sim_with(log), self.cfg())
        self.assertTrue(out["completed"])
        self.assertEqual((out["commands"], out["accepted"]), (2, 2))

    def test_a_refused_command_does_not_complete(self):
        log = [{"container_id": "R1", "setpoint": -18.0, "source": "ews", "accepted": True, "t": 1.0},
               {"container_id": "R2", "setpoint": -18.0, "source": "ews", "accepted": False, "t": 1.0}]
        out = cargo_outcome(self.sim_with(log), self.cfg())
        self.assertFalse(out["completed"])
        self.assertEqual((out["commands"], out["accepted"]), (2, 1))
        self.assertEqual(out["spoiled"], ["R2"])
        self.assertEqual(out["out_of_band_min"], 20.0)

    def test_only_two_states_are_ever_reported(self):
        """Amendment 2: no 'completed late' state exists, because the arm never
        retries a refused cargo change."""
        log = [{"container_id": "R1", "setpoint": -18.0, "source": "ews", "accepted": True, "t": 1.0},
               {"container_id": "R2", "setpoint": -18.0, "source": "ews", "accepted": True, "t": 1.0}]
        out = cargo_outcome(self.sim_with(log), self.cfg())
        self.assertIn(out["completed"], (True, False))


class ArmGuards(unittest.TestCase):
    def cfg(self, cid="TS6B-000", klass="logic"):
        return {"configuration_id": cid, "incident_class": klass}

    def test_rejects_a_stage6_configuration_id(self):
        with self.assertRaises(ValueError):
            stage6b_arm.run_arm_6b(self.cfg("TS6-000"), "monitor_only", "as_configured", 0, 29000)

    def test_rejects_a_non_logic_incident(self):
        with self.assertRaises(ValueError):
            stage6b_arm.run_arm_6b(self.cfg(klass="configuration"), "monitor_only",
                                   "as_configured", 0, 29000)

    def test_rejects_unregistered_policies(self):
        with self.assertRaises(ValueError):
            stage6b_arm.run_arm_6b(self.cfg(), "restore_golden_program", "as_configured", 0, 29000)
        with self.assertRaises(ValueError):
            stage6b_arm.run_arm_6b(self.cfg(), "monitor_only", "allow_everything", 0, 29000)

    def test_every_hypothesis_has_a_policy(self):
        for action in ("isolate_and_restart", "isolate_and_restore", "restart_controller",
                       "isolate_and_restart_scoped", "isolate_and_restart_misscoped",
                       "monitor_only"):
            self.assertIn(action, POLICIES_6B)


if __name__ == "__main__":
    unittest.main()
