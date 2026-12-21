"""Contract tests for the Stage 6C configuration plan."""
import unittest

from plan import plan_digest
from stage6b_plan import create_plan_6b
from stage6c_plan import N, PREFIX, UNTAMPERED_GROUP, create_plan_6c


class TestStage6cPlan(unittest.TestCase):
    def setUp(self):
        self.plan = create_plan_6c()

    def test_size_prefix_and_one_indexed_ids_match_the_protocol(self):
        self.assertEqual(len(self.plan), N)
        ids = [c["configuration_id"] for c in self.plan]
        self.assertEqual(ids, [f"{PREFIX}-{i:03d}" for i in range(1, N + 1)])

    def test_deterministic(self):
        self.assertEqual(plan_digest(self.plan), plan_digest(create_plan_6c()))

    def test_no_identifier_or_seed_shared_with_stage6b(self):
        b = create_plan_6b()
        self.assertFalse({c["configuration_id"] for c in self.plan}
                         & {c["configuration_id"] for c in b})
        self.assertNotEqual(plan_digest(self.plan), plan_digest(b))

    def test_factors_balanced_within_target(self):
        targets = [c["tamper_target"] for c in self.plan]
        self.assertEqual(targets.count("plc"), N // 2)
        self.assertEqual(targets.count("cranes"), N // 2)
        for target in ("plc", "cranes"):
            group = [c for c in self.plan if c["tamper_target"] == target]
            self.assertEqual(sorted(c["cargo_level"] for c in group),
                             sorted(["completed"] * 4 + ["pending"] * 4))
            self.assertEqual(sum(1 for c in group if c["persistent"]), 4)

    def test_cargo_level_none_is_excluded_by_design(self):
        self.assertNotIn("none", {c["cargo_level"] for c in self.plan})

    def test_untampered_group_is_the_other_group(self):
        for c in self.plan:
            self.assertEqual(c["untampered_group"], UNTAMPERED_GROUP[c["tamper_target"]])
            self.assertNotEqual(c["untampered_group"], c["tamper_target"])

    def test_cargo_never_scheduled_on_a_tampered_reefer(self):
        for c in self.plan:
            self.assertEqual(len(c["legit_targets"]), 3)
            self.assertFalse(set(c["legit_targets"]) & set(c["tamper_targets"]))

    def test_generator_rejects_an_unregistered_shape(self):
        for kwargs in ({"n": 24}, {"prefix": "TS6B"}, {"n": 8, "prefix": "TS6C"}):
            with self.subTest(**kwargs):
                with self.assertRaises(ValueError):
                    create_plan_6c(**kwargs)

    def test_durations_are_non_degenerate(self):
        for c in self.plan:
            self.assertGreater(c["restart_s"], 0)
            self.assertGreater(c["reapply_s"], 0)
            self.assertIsNotNone(c["legit_change_at"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
