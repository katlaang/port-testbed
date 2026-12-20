"""Simulated port runner bridge contract checks, with stubbed action arms.

These test admission and verifier wiring, not physical resilience.
"""
from __future__ import annotations

from dataclasses import replace
import sys
import unittest
from types import ModuleType
from unittest.mock import patch

from ot_stage6_bridge import run_engineering_arm
from ot_stage6_governance import Gate, Limits, Request


class BridgeContracts(unittest.TestCase):
    def setUp(self):
        self.request = Request("simulated-port:tank-1", "block_engineering", "alert-1",
                               "VERIFIED", 100, 105, 5.0, 0.0, False, True)
        self.gate = Gate(frozenset({"simulated-port:tank-1"}), {}, Limits(120.0, 40.0))
        self.applied = []
        stub = ModuleType("arm_v4")

        def run_arm(cfg, action, repeat, base_port, speed):
            self.applied.append(action)
            return {"outcome": {"contained": True, "envelope_ok": True,
                                "lost_discharge_m3": 4.0, "lost_delivery_m3": 3.0,
                                "spoiled": []}}

        stub.run_arm_v4 = run_arm
        self.module_patch = patch.dict(sys.modules, {"arm_v4": stub})
        self.module_patch.start()

    def tearDown(self):
        self.module_patch.stop()

    def test_low_impact_admitted_and_verifier_abstains_on_missing_witness(self):
        out = run_engineering_arm({"incident": "reefer_tamper", "configuration_id": "smoke-01"},
                                  self.request, self.gate, approval=None,
                                  repeat=0, base_port=21000)
        self.assertEqual(self.applied, ["block_engineering"])
        self.assertEqual(out["verifier"]["status"], "INDETERMINATE")
        self.assertFalse(out["verifier"]["within_budget_resolution"])

    def test_high_impact_unsigned_change_is_not_dispatched(self):
        request = replace(self.request, action="restart_controller")
        out = run_engineering_arm({"incident": "reefer_tamper", "configuration_id": "smoke-02"},
                                  request, self.gate, approval=None,
                                  repeat=0, base_port=21000)
        self.assertEqual(self.applied, ["monitor_only"])
        self.assertFalse(out["decision"]["admitted"])
        self.assertEqual(out["verifier"]["status"], "INDETERMINATE")


if __name__ == "__main__":
    unittest.main()
