"""Unit tests: physics, the Modbus server against the pymodbus client, fault transforms, gates
and features. Fast tests use synthetic snapshots; one integration test runs a short live arm."""
from __future__ import annotations

import copy
import threading
import unittest

from pymodbus.client import ModbusTcpClient

import faults
import gates
import modbus_plc as mb
from features import FEATURES, extract
from plan import create_plan, plan_digest
from process import OVERFILL_M, build


def cfg_small():
    return {"configuration_id": "t", "ship_rate": 0.7, "pump_rate": 1.2, "out_rate": 0.8, "ambient": 30.0,
            "reefers": [("C1", -18.0), ("C2", 4.0), ("C3", 4.0)], "restart_s": 300}


class Physics(unittest.TestCase):
    def test_level_control_holds_without_tampering(self):
        p = build(cfg_small())
        for _ in range(3000):
            p.step(2.0)
        self.assertLess(p.tanks.max_t1, p.tanks.hh_trip)

    def test_interlock_override_overfills(self):
        p = build(cfg_small())
        p.tanks.hh_trip, p.tanks.pump_enable = 16.0, False
        for _ in range(4000):
            p.step(2.0)
        self.assertGreater(p.tanks.max_t1, OVERFILL_M)

    def test_reefer_warms_after_setpoint_tamper_and_recovers(self):
        p = build(cfg_small())
        r = p.fleet.by_id("C1")
        r.setpoint = 20.0
        for _ in range(600):
            p.step(2.0)
        warm = r.temp
        self.assertGreater(warm, -18.0 + 2.5)
        r.setpoint = -18.0
        for _ in range(3000):
            p.step(2.0)
        self.assertLess(r.temp, warm)

    def test_running_unit_holds_setpoint(self):
        p = build(cfg_small())
        for _ in range(2000):
            p.step(2.0)
        self.assertAlmostEqual(p.fleet.by_id("C2").temp, 4.0, places=6)


class _FakeSim:
    def __init__(self):
        self.cfg = cfg_small()
        self.process = build(self.cfg)


class ModbusServer(unittest.TestCase):
    def setUp(self):
        self.sim, self.lock = _FakeSim(), threading.Lock()
        self.plc = mb.PLC(self.sim)
        self.srv = [mb.start_server(self.plc, 19581, "ops", self.lock), mb.start_server(self.plc, 19582, "ews", self.lock)]

    def tearDown(self):
        for s in self.srv:
            s.shutdown()
            s.server_close()

    def test_standard_client_reads_and_writes(self):
        c = ModbusTcpClient("127.0.0.1", port=19581, timeout=1)
        c.connect()
        regs = c.read_input_registers(0, count=mb.IR_COUNT).registers
        self.assertEqual(regs[mb.IR_MAP_VERSION], 1)
        self.assertEqual(regs[mb.IR_HH_CM], 1350)
        self.assertFalse(c.write_register(mb.HR_HH_CM, 1300).isError())
        self.assertEqual(self.sim.process.tanks.hh_trip, 13.0)
        self.assertTrue(c.read_input_registers(0, count=99).isError())
        c.close()

    def test_blocked_engineering_path_refuses_writes(self):
        self.plc.ews_blocked = True
        c = ModbusTcpClient("127.0.0.1", port=19582, timeout=1)
        c.connect()
        self.assertTrue(c.write_register(mb.HR_HH_CM, 1600).isError())
        self.assertEqual(self.sim.process.tanks.hh_trip, 13.5)
        c.close()
        c = ModbusTcpClient("127.0.0.1", port=19581, timeout=1)
        c.connect()
        self.assertFalse(c.write_register(mb.HR_HH_CM, 1400).isError())   # operations path still works
        c.close()


def _regs(t, t1, t2, qin, qpump, qout, scan):
    r = [0] * mb.IR_COUNT
    r[mb.IR_MAP_VERSION], r[mb.IR_T1_CM], r[mb.IR_T2_CM] = 1, int(t1 * 100), int(t2 * 100)
    r[mb.IR_QIN], r[mb.IR_QPUMP], r[mb.IR_QOUT] = int(qin * 1000), int(qpump * 1000), int(qout * 1000)
    r[mb.IR_VALVE_IN], r[mb.IR_PUMP_ON], r[mb.IR_VALVE_OUT], r[mb.IR_PUMP_ENABLE] = 1, int(qpump > 0), 1, 1
    r[mb.IR_HH_CM], r[mb.IR_SCAN], r[mb.IR_CLOCK_HI], r[mb.IR_CLOCK_LO] = 1350, scan, int(t) >> 16, int(t) & 0xFFFF
    return r


INV = {"C1": "SN-1", "C2": "SN-2", "C3": "SN-3"}


def _reefer(cid, temp, sp, ts):
    return {"schema": "reefer_v1", "container_id": cid, "unit_serial": INV[cid], "temp_c": temp, "setpoint_c": sp,
            "power": True, "compressor": False, "ts": ts, "seq": 1}


def synthetic():
    """Two consistent polls 60 s apart: T1 rising at 0.7 m3/s with the pump off."""
    snap = {"A": {"registers": _regs(1000, 10.0, 6.0, 0.7, 0.0, 0.8, 5),
                  "reefers": {c: _reefer(c, sp, sp, 990) for c, sp in (("C1", -18.0), ("C2", 4.0), ("C3", 4.0))},
                  "window": [1000, 1000]},
            "B": {"registers": _regs(1060, 10.0 + 0.7 * 60 / 400, 6.0 - 0.8 * 60 / 800, 0.7, 0.0, 0.8, 35),
                  "reefers": {c: _reefer(c, sp, sp, 1050) for c, sp in (("C1", -18.0), ("C2", 4.0), ("C3", 4.0))},
                  "window": [1060, 1060]}}
    stale = copy.deepcopy(snap)
    for p, t in (("A", 400), ("B", 460)):
        stale[p]["registers"][mb.IR_CLOCK_LO] = t
        for b in stale[p]["reefers"].values():
            b["ts"] = t - 10
    return snap, stale


def coll_for(cond, place=None):
    snap, stale = synthetic()
    place = place or {"timeout_reefer": "C2", "misattributed_source": "C1", "misattributed_slot": "C2", "spoofed_reefer": "C3"}
    polls = {p: faults.transform(cond, p, snap, stale, place) for p in ("A", "B")}
    return {"polls": polls, "window": {p: snap[p]["window"] for p in ("A", "B")}}


class Gates(unittest.TestCase):
    def test_clean_admitted_by_both(self):
        c = coll_for("clean")
        self.assertTrue(gates.syntactic(c, INV)[0])
        self.assertTrue(gates.consistency(c, INV, 30.0)[0])

    def test_loud_faults_rejected_by_both(self):
        for cond in faults.LOUD:
            c = coll_for(cond)
            self.assertFalse(gates.syntactic(c, INV)[0], cond)
            self.assertFalse(gates.consistency(c, INV, 30.0)[0], cond)

    def test_replay_fails_freshness(self):
        ok, why = gates.syntactic(coll_for("replay"), INV)
        self.assertFalse(ok)
        self.assertIn("NOT_FRESH", why)

    def test_misattribution_and_spoof_pass_syntax_fail_consistency(self):
        for cond in ("misattributed", "spoofed"):
            c = coll_for(cond)
            self.assertTrue(gates.syntactic(c, INV)[0], cond)
            self.assertFalse(gates.consistency(c, INV, 30.0)[0], cond)

    def test_reefer_misattribution_caught_by_inventory(self):
        c = coll_for("misattributed")
        for p in ("A", "B"):
            c["polls"][p]["registers"] = synthetic()[0][p]["registers"]      # tank telemetry clean
        ok, why = gates.consistency(c, INV, 30.0)
        self.assertFalse(ok)
        self.assertIn("INVENTORY_MISMATCH", why)

    def test_placement_deterministic(self):
        ids = ["C1", "C2", "C3", "C4"]
        self.assertEqual(faults.placement(7, "x", 0, ids), faults.placement(7, "x", 0, ids))
        p = faults.placement(7, "x", 0, ids)
        self.assertNotEqual(p["misattributed_source"], p["misattributed_slot"])


class Features(unittest.TestCase):
    def test_extract_has_every_feature(self):
        snap, _ = synthetic()
        f = extract(snap, {"ambient": 30.0, "restart_s": 300}, 13.5, {"C1": -18.0, "C2": 4.0, "C3": 4.0})
        self.assertEqual(set(f), set(FEATURES))
        self.assertAlmostEqual(f["t1_rate_m_per_min"], 0.7 * 60 / 400, places=2)
        self.assertEqual(f["reefer_setpoint_mismatch"], 0)


class Plan(unittest.TestCase):
    def test_plan_is_deterministic_and_balanced(self):
        a, b = create_plan(5, 16), create_plan(5, 16)
        self.assertEqual(plan_digest(a), plan_digest(b))
        self.assertEqual(sum(c["incident"] == "interlock_override" for c in a), 8)
        self.assertEqual(sum(c["persistent"] for c in a), 8)
        self.assertEqual(sum("legit_change_at" in c for c in a), 8)


class Registration(unittest.TestCase):
    def test_protocol_and_plan_match_their_registered_digests(self):
        from run_campaign import registered
        proto = registered()
        self.assertEqual(len(proto["plan"]), proto["configurations"])

    def test_stage2_registration_matches(self):
        from run_stage2 import registered
        proto = registered()
        self.assertEqual(len(proto["plan"]), 30)


class Stage3(unittest.TestCase):
    def test_stage3_registration_matches_its_commit(self):
        """Stage 3 ran from the code at its registration commit 51e892e; later fixes (atomic crane I/O)
        change shared modules, so the registered digests are checked against that commit."""
        import hashlib
        import json
        import subprocess
        from run_stage3 import LOCKED
        proto = json.loads(open("protocol_stage3.json").read())
        try:
            for name in LOCKED:
                blob = subprocess.run(["git", "show", f"51e892e:{name}"], capture_output=True, check=True).stdout
                self.assertEqual(hashlib.sha256(blob).hexdigest(), proto["code_sha256"][name], name)
        except (subprocess.CalledProcessError, FileNotFoundError):
            self.skipTest("git history with commit 51e892e not available")

    def test_noise_is_deterministic_and_off_by_default(self):
        import noise
        cfg = {"configuration_id": "n", "noise": {"level_cm": 1.0}}
        self.assertEqual(noise.gauss(cfg, "level_cm:t1", 10.0), noise.gauss(cfg, "level_cm:t1", 10.0))
        self.assertNotEqual(noise.gauss(cfg, "level_cm:t1", 10.0), noise.gauss(cfg, "level_cm:t1", 12.0))
        self.assertEqual(noise.gauss({"configuration_id": "n"}, "level_cm:t1", 10.0), 0.0)

    def test_crane_interlock_and_override(self):
        c = cfg_small()
        c["cranes"] = [("STS1", [20.0, 48.0])]
        p = build(c)
        for _ in range(600):
            p.step(2.0)
        self.assertEqual(p.cranes[0].overload_lifts, 0)
        self.assertGreater(p.cranes[0].rejected, 0)
        p = build(c)
        p.cranes[0].overload_limit_t = 65.0
        for _ in range(600):
            p.step(2.0)
        self.assertGreater(p.cranes[0].overload_lifts, 0)

    def _v3(self, cond):
        import faults_v3
        snap, stale = synthetic()
        for s_ in (snap, stale):
            for p in ("A", "B"):
                s_[p]["cranes"] = {"STS1": {"Load_t": 25.0, "HoistSpeed_mps": 1.0, "MotorCurrent_A": 550.0,
                                            "OverloadLimit_t": 41.0, "LiftCount": 3, "RejectedCount": 0,
                                            "UnitSerial": "SN-C", "ts": s_[p]["window"][0] if s_ is snap else 400.0}}
        golden = {"hh_trip": 13.5, "pump_enable": True, "overload_limit_t": 41.0,
                  "setpoints": {"C1": -18.0, "C2": 4.0, "C3": 4.0}}
        place = {"spoofed_reefer": "C3", "spoofed_crane": "STS1"}
        polls = {p: faults_v3.transform(cond, p, snap, stale, place, golden) for p in ("A", "B")}
        return {"polls": polls, "window": {p: snap[p]["window"] for p in ("A", "B")}}

    def test_v3_gates(self):
        import gates_v3
        inv = dict(INV, STS1="SN-C")
        noise_cfg = {"level_cm": 1.0, "temp_c": 0.2, "load_t": 0.3, "current_a": 10.0}
        clean = self._v3("clean")
        self.assertTrue(gates_v3.control_v3(clean, inv, ["STS1"], 30.0, noise_cfg, 3.0)[0])
        self.assertFalse(gates_v3.consistency_v3(self._v3("spoofed"), inv, ["STS1"], 30.0, noise_cfg, 3.0)[0])
        for cond in ("replay_fresh", "offset_bias", "consistent_spoof"):
            self.assertTrue(gates_v3.consistency_v3(self._v3(cond), inv, ["STS1"], 30.0, noise_cfg, 3.0)[0], cond)

    def test_control_gate_catches_masked_pump(self):
        import gates_v3
        inv = dict(INV, STS1="SN-C")
        c = self._v3("clean")
        for p in ("A", "B"):
            r = c["polls"][p]["registers"]
            r[mb.IR_T1_CM] += 200          # 12 m: above the pump start level
            r[mb.IR_PUMP_ON] = 0           # pump not running although reported enabled
        self.assertIn("CONTROL_PUMP", gates_v3.control_v3(c, inv, ["STS1"], 30.0, {}, 3.0)[1])

    def test_rule(self):
        from features_v3 import rule
        base = {"hh_deviation_m": 0.0, "pump_enable": 1, "reefer_mismatch_frac": 0.0, "crane_limit_deviation_t": 0.0,
                "planned_cargo_change": 0}
        self.assertEqual(rule(base), "monitor_only")
        self.assertEqual(rule(dict(base, crane_limit_deviation_t=24.0)), "isolate_and_restore")
        self.assertEqual(rule(dict(base, hh_deviation_m=2.5, planned_cargo_change=1)), "restore_config")


class AtomicCraneIO(unittest.TestCase):
    def test_atomic_reads_never_tear(self):
        import threading as th
        import time
        import opcua_crane as oc

        class S:
            pass
        sim = S()
        sim.lock = th.Lock()
        sim.cfg = dict(cfg_small(), cranes=[("STS1", [30.0])], crane_atomic_io=True)
        sim.process = build(sim.cfg)
        sim.serials = {"STS1": "SN"}
        srv = oc.CraneServer(sim, 48620)
        crane, stop = sim.process.cranes[0], th.Event()

        def pub():
            i = 0
            while not stop.is_set():
                with sim.lock:
                    crane.load_t, crane.speed = 30.0, float(i % 2)
                srv.publish()
                i += 1
        t = th.Thread(target=pub)
        t.start()
        torn = total = 0
        seen = set()
        end = time.time() + 3
        try:
            while time.time() < end:
                r = oc.read_cranes(48620, ["STS1"], atomic=True)
                if r and "STS1" in r:
                    c = r["STS1"]
                    total += 1
                    seen.add(c["HoistSpeed_mps"])
                    self.assertEqual(c["Load_t"], 30.0)          # the server really publishes
                    torn += c["MotorCurrent_A"] != 50 + 20 * 30.0 * abs(c["HoistSpeed_mps"])
        finally:
            stop.set()
            t.join()
            srv.stop()
        self.assertGreater(total, 20)
        self.assertEqual(seen, {0.0, 1.0})                       # both sample kinds were read
        self.assertEqual(torn, 0)


class Stage4(unittest.TestCase):
    def _process(self, cranes=None):
        import process_v4
        c = cfg_small()
        if cranes:
            c["cranes"] = cranes
        return process_v4.upgrade(build(c))

    def test_untampered_v4_matches_v3(self):
        p3, p4 = build(dict(cfg_small(), cranes=[("STS1", [20.0, 48.0])])), self._process([("STS1", [20.0, 48.0])])
        for _ in range(1500):
            p3.step(2.0)
            p4.step(2.0)
        self.assertEqual(p3.truth(), p4.truth())

    def test_plc_logic_tamper_overfills_with_golden_configuration(self):
        p = self._process()
        p.tanks.logic_tampered = True
        for _ in range(4000):
            p.step(2.0)
        self.assertGreater(p.tanks.max_t1, OVERFILL_M)
        self.assertEqual((p.tanks.hh_trip, p.tanks.pump_enable), (p.golden["hh_trip"], p.golden["pump_enable"]))

    def test_crane_logic_tamper_lifts_overweight_with_golden_limit(self):
        p = self._process([("STS1", [20.0, 48.0])])
        p.cranes[0].logic_tampered = True
        for _ in range(600):
            p.step(2.0)
        self.assertGreater(p.cranes[0].overload_lifts, 0)
        self.assertEqual(p.cranes[0].overload_limit_t, 41.0)

    def test_plan_v4_balanced(self):
        from plan_v4 import INCIDENTS_V4, create_plan_v4
        a = create_plan_v4(7, 60, "X")
        self.assertEqual(plan_digest(a), plan_digest(create_plan_v4(7, 60, "X")))
        for inc in INCIDENTS_V4:
            self.assertEqual(sum(c["incident"] == inc for c in a), 12)
        self.assertTrue(all(c["crane_atomic_io"] for c in a))
        self.assertEqual(sum(c["incident_class"] == "logic" for c in a), 24)

    def _polls(self):
        snap, _ = synthetic()
        for p in ("A", "B"):
            snap[p]["cranes"] = {"STS1": {"Load_t": 25.0, "HoistSpeed_mps": 1.0, "MotorCurrent_A": 550.0,
                                          "OverloadLimit_t": 41.0, "LiftCount": 3, "RejectedCount": 0,
                                          "UnitSerial": "SN-C", "ts": snap[p]["window"][0]}}
        return snap

    def test_rules_v4(self):
        from rules_v4 import logic_violations, rule_evidence, rule_fallback
        from train_v3 import features_of
        cfg = dict(cfg_small(), cranes=[("STS1", [25.0])], noise={})
        clean = self._polls()
        self.assertEqual(logic_violations(clean, cfg), [])
        f = features_of(clean, cfg)
        self.assertEqual(rule_evidence(f, []), "monitor_only")
        self.assertEqual(rule_fallback(f), "isolate_and_restart")
        self.assertEqual(rule_fallback(dict(f, planned_cargo_change=1)), "restart_controller")
        self.assertEqual(rule_fallback(dict(f, crane_limit_deviation_t=24.0)), "isolate_and_restore")
        bad = self._polls()
        for p in ("A", "B"):
            bad[p]["registers"][mb.IR_T1_CM] = 1400       # above the trip level with the inlet open
            bad[p]["cranes"]["STS1"]["Load_t"] = 48.0      # and a crane hoisting over its limit
        v = logic_violations(bad, cfg)
        self.assertTrue(any(x.startswith("INTERLOCK") for x in v) and any(x.startswith("CRANE") for x in v))
        self.assertEqual(rule_evidence(f, v), "isolate_and_restart")
        self.assertEqual(rule_evidence(dict(f, planned_cargo_change=1), v), "restart_controller")
        self.assertEqual(rule_evidence(dict(f, hh_deviation_m=2.5), v), "isolate_and_restore")   # configuration first

    def test_stage4_registration_matches(self):
        import os
        if not os.path.exists("protocol_stage4.json"):
            self.skipTest("stage 4 not registered yet")
        from run_stage4 import registered
        self.assertEqual(len(registered("train")["plan"]), 60)
        self.assertEqual(len(registered("test")["plan"]), 60)


class Stage5(unittest.TestCase):
    def test_plan_v5_false_alarms_only(self):
        from plan_v5 import create_plan_v5
        a = create_plan_v5(11, 60, "F")
        self.assertEqual(plan_digest(a), plan_digest(create_plan_v5(11, 60, "F")))
        self.assertTrue(all(c["incident"] == "false_alarm" and not c["persistent"] for c in a))
        for lvl in ("low", "mid", "high"):
            self.assertEqual(sum(c["noise_level"] == lvl for c in a), 20)
        self.assertEqual(sum("legit_targets" in c for c in a), 30)

    def test_false_alarm_tamper_changes_nothing(self):
        from arm_v5 import ActorsV5

        class FakeSim:
            cfg = {"incident": "false_alarm"}

            def now(self):
                return 600.0
        actor = ActorsV5.__new__(ActorsV5)
        actor.sim, actor.log = FakeSim(), []
        actor.tamper()
        self.assertEqual(actor.log, [{"t": 600.0, "event": "false_alarm"}])

    def test_stage5_registration_matches(self):
        import os
        if not os.path.exists("protocol_stage5.json"):
            self.skipTest("stage 5 not registered yet")
        from run_stage5 import registered
        self.assertEqual(len(registered("test")["plan"]), 60)


class Stage6(unittest.TestCase):
    def test_plan_v6_half_false_alarms(self):
        from collections import Counter
        from plan_v6 import create_plan_v6
        a = create_plan_v6(13, 60, "H")
        self.assertEqual(plan_digest(a), plan_digest(create_plan_v6(13, 60, "H")))
        c = Counter(x["incident"] for x in a)
        self.assertEqual(c["false_alarm"], 30)
        for inc in ("interlock_override", "reefer_tamper", "crane_overload_override", "plc_logic_tamper", "crane_logic_tamper"):
            self.assertEqual(c[inc], 6)
        self.assertTrue(all(x["crane_atomic_io"] for x in a))
        self.assertTrue(all(not x["persistent"] for x in a if x["incident"] == "false_alarm"))

    def test_hybrid_keeps_rule_unless_clearly_better(self):
        from train_v6 import SelectorV6

        class Fake(SelectorV6):
            def __init__(self, preds):
                self.preds = preds
            def in_range(self, feat):
                return True
            def predict(self, feat):
                return self.preds
        base = {a: {"p_success": 0.1, "p_breach": 0.0, "disruption_upper": 0.0} for a in
                ("monitor_only", "block_engineering", "restore_config", "isolate_and_restore", "restart_controller", "isolate_and_restart")}
        p = dict(base, isolate_and_restart={"p_success": 0.5, "p_breach": 0.0, "disruption_upper": 0.0})
        s = Fake(p)
        self.assertEqual(s.hybrid({}, "monitor_only", 0.3), ("isolate_and_restart", "OVERRIDE"))
        self.assertEqual(s.hybrid({}, "monitor_only", 0.5), ("monitor_only", "RULE"))
        self.assertEqual(s.hybrid({}, "monitor_only", "never"), ("monitor_only", "RULE"))
        unsafe = dict(p, isolate_and_restart={"p_success": 0.9, "p_breach": 0.9, "disruption_upper": 0.0})
        self.assertEqual(Fake(unsafe).hybrid({}, "monitor_only", 0.0)[0], "monitor_only")
        self.assertEqual(s.hybrid(None, "restore_config", 0.0), ("restore_config", "RULE"))

    def test_stage6_registration_matches(self):
        import os
        if not os.path.exists("protocol_stage6.json"):
            self.skipTest("stage 6 not registered yet")
        from run_stage6 import registered
        self.assertEqual(len(registered("train")["plan"]), 60)
        self.assertEqual(len(registered("test")["plan"]), 60)


if __name__ == "__main__":
    unittest.main()
