import unittest
from dataclasses import replace

from ot_shadow import Sample, indicators, propose, RECOVER, MONITOR, evidence
from run_ot_shadow import governed, observe, cargo, create_plan_v4


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.cfg = create_plan_v4(79001, 1, "UNIT")[0]
        self.window = [Sample(i*5, 10., False, True, ((20., 1., 450.),)*2)
                       for i in range(61)]

    def test_short_stale_and_nonfinite(self):
        for bad in (self.window[:-1], self.window[::-1],
                    [replace(self.window[0], level=float("nan"))]+self.window[1:]):
            with self.assertRaises(ValueError):
                indicators(bad, 300)

    def test_transient_lift(self):
        self.window[40] = replace(self.window[40], cranes=((50., 1., 1050.), (5., 0., 50.)))
        self.assertFalse(evidence(self.window[-13::12], .02, .6))
        self.assertTrue(evidence(self.window, .02, .6))
        self.assertEqual(indicators(self.window, 300)[3], 50.)

    def test_no_action_without_support(self):
        for args in [(False, False, 0), (True, True, 0), (True, False, None),
                     (True, False, float("nan")), (True, False, .1)]:
            self.assertEqual(propose(*args)[0], MONITOR)
        self.assertEqual(propose(True, False, .09)[0], RECOVER)

    def test_gate(self):
        self.assertFalse(governed(self.cfg, self.window, False).admitted)
        self.assertTrue(governed(self.cfg, self.window).admitted)
        for change in (dict(legit_change_at=500), dict(restart_s=601)):
            self.assertFalse(governed(dict(self.cfg, **change), self.window).admitted)

    def test_metadata_does_not_change_observations(self):
        other = dict(self.cfg, incident="different", persistent=True, configuration_id="B")
        self.assertEqual(observe(self.cfg, "normal", 1), observe(other, "normal", 1))

    def test_cargo_counterfactual(self):
        self.assertEqual(cargo(dict(self.cfg, restart_s=120)), 0)
        self.assertGreater(cargo(dict(self.cfg, ambient=38, restart_s=600)), 0)
