"""Stage 7 flow accounting and conservative verification contract tests.

All values are unit fixtures, NOT OT campaign outcomes.
"""
from __future__ import annotations

from dataclasses import replace
import math
import unittest

from ot_stage6_governance import Limits, OracleEvidence, Request
from ot_stage7_flow import SignedFlow, verified_flow_verdict


class SignedFlowContracts(unittest.TestCase):
    def test_surplus_is_not_a_negative_cost(self):
        f = SignedFlow(-3.2, -2.4)
        self.assertAlmostEqual(f.signed_total_m3, -5.6)
        self.assertEqual(f.nonoffsetting_shortfall_m3, 0)
        self.assertAlmostEqual(f.surplus_m3, 5.6)

    def test_one_surplus_must_not_cancel_a_different_shortfall(self):
        f = SignedFlow(20.0, -19.0)
        self.assertAlmostEqual(f.signed_total_m3, 1.0)
        self.assertAlmostEqual(f.nonoffsetting_shortfall_m3, 20.0)
        self.assertAlmostEqual(f.surplus_m3, 19.0)

    def test_one_loss_one_zero(self):
        f = SignedFlow(0, 23.5)
        self.assertEqual(f.nonoffsetting_shortfall_m3, 23.5)

    def test_bad_numeric_inputs_fail_closed(self):
        for v in (None, "3", True, math.nan, math.inf, -math.inf):
            with self.subTest(v=v), self.assertRaises(ValueError):
                SignedFlow(v, 0.0)
            with self.subTest(v=v), self.assertRaises(ValueError):
                SignedFlow(0.0, v)


class IndependentStage7VerifierContracts(unittest.TestCase):
    def setUp(self):
        self.request = Request(
            "simulated-port:TS7-SMOKE", "isolate_and_restore", "e1",
            "VERIFIED", 100.0, 101.0, 0, 0, False, True,
        )
        self.observation = OracleEvidence(
            "simulated-port:TS7-SMOKE", True, True, True, True, True,
            None, 0.0, 0,
        )
        self.limits = Limits(max_lost_flow_m3=100.0,
                             max_controller_unavailable_s=60.0)

    def judge(self, flow, obs=None):
        return verified_flow_verdict(
            self.request, obs if obs is not None else self.observation,
            flow, self.limits, dispatched_action="isolate_and_restore",
        )

    def test_signed_surplus_allows_verification_with_all_other_proofs(self):
        self.assertEqual(self.judge(SignedFlow(-3.2, -2.4)).status, "VERIFIED")

    def test_positive_shortfall_within_limits(self):
        self.assertEqual(self.judge(SignedFlow(25, 50)).status, "VERIFIED")

    def test_nonoffsetting_loss_over_budget_denied_even_if_net_negative(self):
        self.assertEqual(self.judge(SignedFlow(110, -200)).status, "NOT_VERIFIED")

    def test_missing_raw_signed_flow_abstains(self):
        self.assertEqual(self.judge(None).status, "INDETERMINATE")

    def test_known_safety_failure_overrides_missing_flow(self):
        obs = replace(self.observation, process_envelope_ok=False)
        self.assertEqual(self.judge(None, obs).status, "NOT_VERIFIED")

    def test_known_uncontained_security_overrides_missing_flow(self):
        obs = replace(self.observation, security_contained=False)
        self.assertEqual(self.judge(None, obs).status, "NOT_VERIFIED")

    def test_missing_scope_abstains_even_on_signed_surplus(self):
        obs = replace(self.observation, scope_complete=None)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "INDETERMINATE")

    def test_stale_observation_abstains(self):
        obs = replace(self.observation, observation_fresh=False)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "INDETERMINATE")

    def test_incident_unresolved_is_not_verified(self):
        obs = replace(self.observation, security_contained=False)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "NOT_VERIFIED")

    def test_process_envelope_breach_is_not_verified(self):
        obs = replace(self.observation, process_envelope_ok=False)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "NOT_VERIFIED")

    def test_spoiled_cargo_is_not_verified(self):
        obs = replace(self.observation, spoiled_units=1)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "NOT_VERIFIED")

    def test_controller_downtime_over_limit_is_not_verified(self):
        obs = replace(self.observation, controller_unavailable_s=70)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "NOT_VERIFIED")

    def test_no_security_incident_never_credited_as_recovery(self):
        obs = replace(self.observation, incident_present=False)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "NOT_VERIFIED")

    def test_missing_control_state_abstains(self):
        obs = replace(self.observation, controller_unavailable_s=None)
        self.assertEqual(self.judge(SignedFlow(-3, -3), obs).status, "INDETERMINATE")


if __name__ == "__main__":
    unittest.main()
