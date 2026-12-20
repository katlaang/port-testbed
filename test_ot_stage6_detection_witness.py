"""Stage 6 sensor provenance and independent process-witness contract tests.

Fixtures are synthetic, not evidence from an OT incident campaign.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ot_stage6_detection import DetectionIntake, SignedAlert, make_signed_alert
from ot_stage6_governance import Limits, Request, independent_verdict
from ot_stage6_witness import ProcessWitness


def pub(key):
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


class SignedDetectionContracts(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.intake = DetectionIntake({"sensor-A": pub(self.key)},
                                      frozenset({"simulated-port:TS6-001"}))
        self.payload = dict(source_id="sensor-A", target="simulated-port:TS6-001",
                            alert_id="a-1", kind="configuration_deviation",
                            observation_bytes=b"sensor-reading-not-ground-truth",
                            observed_at_s=100.0, issued_at_s=101.0,
                            expires_at_s=220.0)

    def admit(self, alert, now_s):
        return self.intake.admit(alert, now_s, self.payload['observation_bytes'])

    def sign(self, **updates):
        return make_signed_alert(self.key, **(self.payload | updates))

    def test_signed_valid_alert_admitted(self):
        a = self.admit(self.sign(), 105.0)
        self.assertTrue(a.admitted)
        self.assertEqual(a.kind, "configuration_deviation")
        self.assertEqual(len(a.evidence_id), 64)

    def test_missing_raw_observation_rejected(self):
        self.assertEqual(self.intake.admit(self.sign(), 105.0).code, 'OBSERVATION_DIGEST_MISMATCH_OR_MISSING')

    def test_replay_rejected(self):
        signed = self.sign()
        self.assertTrue(self.admit(signed, 105.0).admitted)
        self.assertEqual(self.admit(signed, 106.0).code, "ALERT_REPLAY")

    def test_signature_tampering_rejected(self):
        signed = self.sign()
        invalid = SignedAlert(signed.payload | {"kind": "observed_anomaly"},
                              signed.signature_b64)
        self.assertEqual(self.admit(invalid, 105.0).code, "ALERT_SIGNATURE_INVALID")

    def test_stale_and_future_alerts_rejected(self):
        self.assertEqual(self.admit(self.sign(), 281.0).code, "STALE_OR_FUTURE_ALERT")
        self.assertEqual(self.admit(self.sign(issued_at_s=150.0), 105.0).code,
                         "STALE_OR_FUTURE_ALERT")

    def test_unknown_sensor_and_target_rejected(self):
        self.assertEqual(self.admit(self.sign(source_id="other"), 105.0).code,
                         "UNREGISTERED_SENSOR")
        self.assertEqual(self.admit(self.sign(target="simulated-port:bad"), 105.0).code,
                         "UNREGISTERED_TARGET")

    def test_malformed_signature_rejected(self):
        a = self.sign()
        self.assertEqual(self.admit(SignedAlert(a.payload, "!bad-base64!"), 105.0).code,
                         "ALERT_SIGNATURE_INVALID")


class FakeSim:
    def __init__(self):
        self.lock = __import__("threading").Lock()
        self.plc = SimpleNamespace(ews_blocked=True)
        self.gateway = SimpleNamespace(ews_blocked=True)
        self.crane_server = SimpleNamespace(ews_blocked=True)
        self.process = SimpleNamespace(
            t=100.0,
            tanks=SimpleNamespace(halted_until=-1.0, max_t1=9.0),
            fleet=SimpleNamespace(halted_until=-1.0,
                reefers=[SimpleNamespace(container_id="r1", out_of_band_s=0.0)]),
            cranes=[SimpleNamespace(crane_id="c1", halted_until=-1.0,
                                    overload_lifts=0)])


class IndependentWitnessContracts(unittest.TestCase):
    def setUp(self):
        self.witness = ProcessWitness(frozenset({"r1"}), frozenset({"c1"}),
                                      "simulated-port:TS6-001")
        self.sim = FakeSim()
        self.request = Request("simulated-port:TS6-001", "block_engineering",
                               "e1", "VERIFIED", 100.0, 100.0, 3.0, 0.0, False, True)

    def record(self):
        self.witness.observe(self.sim)
        self.sim.process.t = 110.0
        self.witness.observe(self.sim)
        return self.witness.prepare(request=self.request,
            final_truth={"reefers": {"r1": {}}, "cranes": {"c1": {}}},
            contained=True, envelope_ok=True, spoiled_count=0,
            lost_flow_m3=3.0, t_final=110.0, incident_present=True,
            action="block_engineering")

    def test_complete_observation_can_verify(self):
        ev, d = self.record()
        self.assertTrue(d["scope_complete"])
        self.assertEqual(independent_verdict(self.request, ev, Limits(50, 50),
                                           dispatched_action="block_engineering").status,
                         "VERIFIED")

    def test_missing_asset_cannot_verify(self):
        self.sim.process.cranes = []
        ev, detail = self.record()
        self.assertFalse(detail["scope_complete"])
        self.assertEqual(independent_verdict(self.request, ev, Limits(50, 50),
                                           dispatched_action="block_engineering").status,
                         "INDETERMINATE")

    def test_failed_engineering_isolation_cannot_verify(self):
        self.sim.gateway.ews_blocked = False
        ev, detail = self.record()
        self.assertFalse(detail["engineering_enforcement_valid"])
        self.assertEqual(independent_verdict(self.request, ev, Limits(50, 50),
                                           dispatched_action="block_engineering").status,
                         "INDETERMINATE")

    def test_process_restart_is_measured_independently(self):
        self.sim.process.tanks.halted_until = 120.0
        self.witness.observe(self.sim)
        self.sim.process.t = 106.0
        self.witness.observe(self.sim)
        self.sim.process.t = 112.0
        self.witness.observe(self.sim)
        self.assertEqual(self.witness.controller_output_unavailable_s, 12.0)

    def test_torn_observation_window_is_not_verified(self):
        self.witness.observe(self.sim)
        self.sim.process.t = 200.0
        self.witness.observe(self.sim)
        ev, d = self.witness.prepare(request=self.request,
            final_truth={"reefers": {"r1": {}}, "cranes": {"c1": {}}},
            contained=True, envelope_ok=True, spoiled_count=0,
            lost_flow_m3=3.0, t_final=200.0, incident_present=True,
            action="block_engineering")
        self.assertFalse(d["observation_window_complete"])
        self.assertEqual(independent_verdict(self.request, ev, Limits(50, 50),
                                           dispatched_action="block_engineering").status,
                         "INDETERMINATE")


if __name__ == "__main__":
    unittest.main()
