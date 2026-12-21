"""Pin the Stage 6C scorer's descriptive schema and its unit handling.

The first version of this scorer reported one `mean_untampered_output` that
averaged cubic metres against crane lifts, which is not a physical quantity.
These tests fix the split so it cannot silently come back, and check the
denominator guard and the completeness refusal on synthetic rows, since the
campaign's own records cannot be read from this environment.
"""
import json
import unittest

import evaluate_stage6c as E


def row(cid, pol, group, *, discharged=1000.0, delivered=500.0, lifts=60,
        contained=True, envelope=True, rep=0):
    return {
        "configuration_id": cid, "repeat": rep, "response_policy": pol,
        "governance_policy": E.GOVERNANCE_6C, "dispatched_action": pol,
        "untampered_group": group,
        "governed_action": {"decision": {"code": "ADMITTED"}},
        "oracle_truth": {"discharged": discharged, "delivered": delivered, "t": 4000.0},
        "outcome": {"contained": contained, "envelope_ok": envelope, "spoiled": [],
                    "crane_lifts": lifts, "reefer_out_of_band_min": 0.0,
                    "overload_lifts": 0, "lost_discharge_m3": 0.0,
                    "lost_delivery_m3": 0.0},
        "verdict_status": "VERIFIED", "stage6b_verdict_status": "VERIFIED",
        "verdicts_agree": True,
    }


class TestUnitSplit(unittest.TestCase):
    def test_tank_and_crane_means_are_reported_separately(self):
        rows = [row("C1", p, "tanks", discharged=1000.0, delivered=500.0)
                for p in (E.CONTROL, "isolate_and_restart_scoped")]
        rows += [row("C2", p, "cranes", lifts=80)
                 for p in (E.CONTROL, "isolate_and_restart_scoped")]
        plan = [{"configuration_id": "C1", "untampered_group": "tanks"},
                {"configuration_id": "C2", "untampered_group": "cranes"}]
        res = E.score(rows, {"plan": plan, "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        d = res["descriptive"]["isolate_and_restart_scoped"]
        self.assertEqual(d["untampered_tank_m3"], 1500.0)
        self.assertEqual(d["untampered_crane_lifts"], 80.0)
        self.assertEqual(d["arms_by_untampered_group"], {"tanks": 1, "cranes": 1})

    def test_the_mixed_mean_is_gone(self):
        rows = [row("C1", p, "tanks") for p in (E.CONTROL, "isolate_and_restart")]
        res = E.score(rows, {"plan": [{"configuration_id": "C1"}], "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        for block in res["descriptive"].values():
            self.assertNotIn("mean_untampered_output", block)

    def test_group_with_no_arms_reports_none_rather_than_zero(self):
        rows = [row("C1", p, "tanks") for p in (E.CONTROL, "isolate_and_restart")]
        res = E.score(rows, {"plan": [{"configuration_id": "C1"}], "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        self.assertIsNone(res["descriptive"]["isolate_and_restart"]["untampered_crane_lifts"])

    def test_retained_fraction_is_also_split_by_group(self):
        rows = [row("C1", E.CONTROL, "tanks", discharged=1000.0, delivered=0.0),
                row("C1", "isolate_and_restart_scoped", "tanks",
                    discharged=1000.0, delivered=0.0),
                row("C1", "isolate_and_restart", "tanks", discharged=800.0, delivered=0.0)]
        res = E.score(rows, {"plan": [{"configuration_id": "C1"}], "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        by = res["retained_fraction_by_group"]
        self.assertEqual(by["isolate_and_restart_scoped"]["tanks"], 1.0)
        self.assertEqual(by["isolate_and_restart"]["tanks"], 0.8)
        self.assertIsNone(by["isolate_and_restart"]["cranes"])
        self.assertNotIn(E.CONTROL, by)


class TestDenominatorGuard(unittest.TestCase):
    def test_zero_control_output_excludes_the_configuration(self):
        rows = [row("C1", E.CONTROL, "cranes", lifts=0),
                row("C1", "isolate_and_restart_scoped", "cranes", lifts=0)]
        res = E.score(rows, {"plan": [{"configuration_id": "C1"}], "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        self.assertEqual([e["configuration_id"] for e in res["excluded_configurations"]],
                         ["C1"])

    def test_more_than_four_exclusions_makes_the_endpoint_not_estimable(self):
        rows = []
        for i in range(5):
            rows += [row(f"C{i}", E.CONTROL, "cranes", lifts=0),
                     row(f"C{i}", "isolate_and_restart_scoped", "cranes", lifts=0)]
        res = E.score(rows, {"plan": [{"configuration_id": f"C{i}"} for i in range(5)],
                             "repeats": 1, "protocol_sha256": "x", "plan_sha256": "y"})
        self.assertFalse(res["primary_estimable"])
        self.assertFalse(res["H4a_1_scoping_spares_untampered_group"]["supported"])

    def test_no_ratio_is_computed_against_a_non_positive_denominator(self):
        rows = [row("C1", E.CONTROL, "cranes", lifts=0),
                row("C1", "isolate_and_restart_scoped", "cranes", lifts=5)]
        frac, _control, _excluded = E.retained(rows)
        self.assertEqual(frac, {})


class TestOutputIsStrictJson(unittest.TestCase):
    def test_no_nan_in_the_scored_document(self):
        rows = [row("C1", p, "tanks") for p in
                (E.CONTROL, "isolate_and_restart", "isolate_and_restart_scoped")]
        res = E.score(rows, {"plan": [{"configuration_id": "C1"}], "repeats": 1,
                             "protocol_sha256": "x", "plan_sha256": "y"})
        self.assertNotIn("NaN", json.dumps(res))
        self.assertIsNotNone(json.loads(json.dumps(res)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
