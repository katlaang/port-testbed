"""Contract tests for the Stage 6B verdict adapter.

The adapter must differ from the Stage 6 verdict on exactly one thing: a
negative `lost_flow_m3`. Everything else must agree, or the adapter is
re-litigating a frozen study rather than fixing a defect.
"""
import itertools
import unittest

from ot_stage6_governance import (Limits, OracleEvidence, Request,
                                  independent_verdict)
from stage6b_verdict import corrected_verdict

LIMITS = Limits(max_lost_flow_m3=5.0, max_controller_unavailable_s=600.0)


def req(target="tanks"):
    return Request(target=target, action="restart_controller", evidence_id="e1",
                   evidence_status="verified", observed_at_s=10.0, now_s=20.0,
                   predicted_lost_flow_m3=1.0, predicted_controller_unavailable_s=100.0,
                   planned_cargo_change=False, evidence_source_registered=True)


def ev(**over):
    base = dict(target="tanks", scope_complete=True, observation_fresh=True,
                incident_present=True, security_contained=True, process_envelope_ok=True,
                lost_flow_m3=1.0, controller_unavailable_s=100.0, spoiled_units=0)
    base.update(over)
    return OracleEvidence(**base)


class TestTheCorrection(unittest.TestCase):
    def test_surplus_flow_is_verified_not_indeterminate(self):
        """The defect, stated as a test. A flow surplus is a good outcome."""
        e = ev(lost_flow_m3=-32.62)
        old = independent_verdict(req(), e, LIMITS, dispatched_action="restart_controller")
        new = corrected_verdict(req(), e, LIMITS, dispatched_action="restart_controller")
        self.assertEqual(old.status, "INDETERMINATE")
        self.assertEqual(old.reason, "INCOMPLETE_ORACLE_MEASUREMENTS")
        self.assertEqual(new.status, "VERIFIED")
        self.assertTrue(new.within_budget_resolution)

    def test_surplus_still_fails_on_an_unavailability_breach(self):
        """The correction must not become a blanket pass."""
        e = ev(lost_flow_m3=-10.0, controller_unavailable_s=601.0)
        v = corrected_verdict(req(), e, LIMITS, dispatched_action="restart_controller")
        self.assertEqual(v.status, "NOT_VERIFIED")
        self.assertEqual(v.reason, "OBSERVED_SERVICE_BUDGET_BREACH")

    def test_negative_duration_is_still_indeterminate(self):
        """A negative duration is impossible and must still abstain."""
        v = corrected_verdict(req(), ev(controller_unavailable_s=-1.0), LIMITS,
                              dispatched_action="restart_controller")
        self.assertEqual(v.status, "INDETERMINATE")
        self.assertEqual(v.reason, "INVALID_UNAVAILABILITY_DURATION")

    def test_missing_and_non_finite_flow_still_abstains(self):
        for bad in (None, float("nan"), float("inf"), "0.0"):
            with self.subTest(bad=bad):
                v = corrected_verdict(req(), ev(lost_flow_m3=bad), LIMITS,
                                      dispatched_action="restart_controller")
                self.assertEqual(v.status, "INDETERMINATE")
                self.assertEqual(v.reason, "INCOMPLETE_ORACLE_MEASUREMENTS")


class TestAgreementEverywhereElse(unittest.TestCase):
    def test_identical_on_every_non_negative_flow_combination(self):
        """Exhaustive: the two must agree wherever lost_flow_m3 >= 0."""
        flows = [0.0, 1.0, 5.0, 5.0001, 99.0]
        durs = [0.0, 100.0, 600.0, 600.1]
        spoils = [0, 1, 15]
        bools = [True, False, None]
        checked = 0
        for flow, dur, spoil, contained, envelope, incident, fresh, scope in itertools.product(
                flows, durs, spoils, bools, bools, bools, bools, bools):
            e = ev(lost_flow_m3=flow, controller_unavailable_s=dur, spoiled_units=spoil,
                   security_contained=contained, process_envelope_ok=envelope,
                   incident_present=incident, observation_fresh=fresh, scope_complete=scope)
            for act in ("monitor_only", "restart_controller"):
                old = independent_verdict(req(), e, LIMITS, dispatched_action=act)
                new = corrected_verdict(req(), e, LIMITS, dispatched_action=act)
                self.assertEqual((old.status, old.reason, old.within_budget_resolution),
                                 (new.status, new.reason, new.within_budget_resolution),
                                 f"diverged at flow={flow} dur={dur} spoil={spoil} "
                                 f"contained={contained} env={envelope} inc={incident} "
                                 f"fresh={fresh} scope={scope} act={act}")
                checked += 1
        self.assertGreater(checked, 3000)

    def test_identical_on_absent_wrong_target_and_missing_spoilage(self):
        cases = [None, ev(target="fleet"), ev(spoiled_units=None), ev(spoiled_units=-1),
                 ev(scope_complete=None), ev(observation_fresh=False)]
        for e in cases:
            for act in ("monitor_only", "restart_controller"):
                with self.subTest(e=e, act=act):
                    old = independent_verdict(req(), e, LIMITS, dispatched_action=act)
                    new = corrected_verdict(req(), e, LIMITS, dispatched_action=act)
                    self.assertEqual((old.status, old.reason), (new.status, new.reason))

    def test_safety_breach_outranks_a_surplus(self):
        """A surplus must not rescue an arm that breached the envelope or spoiled cargo."""
        for over in ({"process_envelope_ok": False}, {"spoiled_units": 15}):
            with self.subTest(over=over):
                e = ev(lost_flow_m3=-20.0, **over)
                v = corrected_verdict(req(), e, LIMITS, dispatched_action="restart_controller")
                self.assertEqual(v.status, "NOT_VERIFIED")
                self.assertEqual(v.reason, "OBSERVED_PROCESS_SAFETY_BREACH")


if __name__ == "__main__":
    unittest.main(verbosity=2)
