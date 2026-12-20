"""Contract checks only; synthetic fixtures are not measured OT results."""
from __future__ import annotations
import base64
import dataclasses
import unittest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ot_stage6_governance import Approval, Gate, Limits, OracleEvidence, Request, canonical_bytes, independent_verdict
from ot_stage6_score import summarize


class GovernanceContracts(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.gate = Gate(frozenset({"simulated-port:tank-1"}), {"operator": public}, Limits(120.0, 40.0))
        self.req = Request("simulated-port:tank-1", "block_engineering", "alert-1", "VERIFIED",
                           100.0, 105.0, 10.0, 0.0, False, True)

    def approval(self, req, nonce="nonce-1", expire=120):
        payload = {"target": req.target, "action": req.action, "evidence_id": req.evidence_id,
                   "issued_at_s": 100, "expires_at_s": expire, "nonce": nonce, "approver": "operator"}
        return Approval("operator", payload,
                        base64.b64encode(self.key.sign(canonical_bytes(payload))).decode())

    def test_low_impact_action_is_allowed(self):
        self.assertTrue(self.gate.decide(self.req).admitted)

    def test_unknown_or_live_target_denied(self):
        self.assertFalse(self.gate.decide(dataclasses.replace(self.req, target="plc:production")).admitted)

    def test_unknown_action_denied(self):
        self.assertFalse(self.gate.decide(dataclasses.replace(self.req, action="write_controller")).admitted)

    def test_missing_or_stale_evidence_denied(self):
        for r in (dataclasses.replace(self.req, evidence_source_registered=False),
                  dataclasses.replace(self.req, evidence_status="INDETERMINATE"),
                  dataclasses.replace(self.req, observed_at_s=-1000),
                  dataclasses.replace(self.req, observed_at_s=1000)):
            self.assertFalse(self.gate.decide(r).admitted)

    def test_budget_and_maintenance_limit(self):
        self.assertFalse(self.gate.decide(dataclasses.replace(self.req, predicted_lost_flow_m3=500)).admitted)
        self.assertFalse(self.gate.decide(dataclasses.replace(self.req, planned_cargo_change=True)).admitted)

    def test_approval_signed_and_bound(self):
        req = dataclasses.replace(self.req, action="restart_controller")
        self.assertFalse(self.gate.decide(req).admitted)
        sig = self.approval(req)
        self.assertFalse(self.gate.decide(dataclasses.replace(req, evidence_id="other"), sig).admitted)
        self.assertTrue(self.gate.decide(req, sig).admitted)
        self.assertFalse(self.gate.decide(req, sig).admitted)

    def test_expired_or_tampered_signature(self):
        req = dataclasses.replace(self.req, action="restart_controller")
        self.assertFalse(self.gate.decide(req, self.approval(req, expire=105)).admitted)
        sig = self.approval(req)
        changed = dataclasses.replace(sig, payload={**sig.payload, "approver": "other"})
        self.assertFalse(self.gate.decide(req, changed).admitted)

    def observation(self, **kwargs):
        base = OracleEvidence("simulated-port:tank-1", True, True, True, True, True, 10.0, 0.0, 0)
        return dataclasses.replace(base, **kwargs)

    def test_verifier_requires_independent_complete_evidence(self):
        self.assertEqual(independent_verdict(self.req, self.observation(), self.gate.limits,
                         dispatched_action="block_engineering").status, "VERIFIED")
        self.assertEqual(independent_verdict(self.req, self.observation(scope_complete=None),
                         self.gate.limits, dispatched_action="block_engineering").status, "INDETERMINATE")
        self.assertEqual(independent_verdict(self.req, self.observation(controller_unavailable_s=None),
                         self.gate.limits, dispatched_action="block_engineering").status, "INDETERMINATE")

    def test_verifier_does_not_call_process_damage_success(self):
        for e in (self.observation(security_contained=False),
                  self.observation(process_envelope_ok=False),
                  self.observation(spoiled_units=1), self.observation(lost_flow_m3=130)):
            self.assertEqual(independent_verdict(self.req, e, self.gate.limits,
                             dispatched_action="block_engineering").status, "NOT_VERIFIED")

    def test_false_alarm_does_not_count_as_recovered_incident(self):
        self.assertEqual(independent_verdict(self.req, self.observation(incident_present=False), self.gate.limits,
                         dispatched_action="monitor_only").status, "NOT_APPLICABLE")


class PairedScoreContracts(unittest.TestCase):
    @staticmethod
    def arm(config, rep, policy, verdict, incident=True, action="block_engineering"):
        return {"configuration_id": config, "repeat": rep, "policy": policy,
                "verdict_status": verdict, "incident_present": incident,
                "within_budget_resolution": verdict == "VERIFIED",
                "dispatched_action": action}

    def test_configurations_not_repeats_are_independent(self):
        a = self.arm
        data = [a("c1", 0, "learned", "VERIFIED"), a("c1", 0, "rule", "NOT_VERIFIED"),
                a("c1", 1, "learned", "VERIFIED"), a("c1", 1, "rule", "NOT_VERIFIED"),
                a("c2", 0, "learned", "NOT_VERIFIED"), a("c2", 0, "rule", "VERIFIED")]
        result = summarize(data, learned="learned", baseline="rule", resamples=200)
        self.assertEqual(result["unique_configurations"], 2)
        self.assertEqual(result["paired_incident_episodes"], 3)
        self.assertEqual(result["paired_difference"], 0)

    def test_incomplete_pairs_recorded(self):
        result = summarize([self.arm("c1", 0, "learned", "VERIFIED")],
                           learned="learned", baseline="rule")
        self.assertEqual(result["status"], "NO_COMPLETE_INCIDENT_PAIRS")
        self.assertEqual(len(result["incomplete_pairs"]), 1)

    def test_false_alarm_is_not_counted_as_security_success(self):
        a = self.arm
        data = [a("c1", 0, "learned", "NOT_VERIFIED", False, "restart_controller"),
                a("c1", 0, "rule", "NOT_APPLICABLE", False, "monitor_only")]
        result = summarize(data, learned="learned", baseline="rule")
        self.assertEqual(result["false_alarms"]["learned_actuated"], 1)
        self.assertEqual(result["false_alarms"]["rule_actuated"], 0)

    def test_false_alarm_verified_rejected(self):
        with self.assertRaises(ValueError):
            summarize([self.arm("c1", 0, "learned", "VERIFIED", False),
                       self.arm("c1", 0, "rule", "NOT_APPLICABLE", False)],
                      learned="learned", baseline="rule")


if __name__ == "__main__":
    unittest.main()
