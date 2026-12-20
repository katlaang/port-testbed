"""Contract checks for the Stage 6B gate. Synthetic fixtures, not measured results.

The central test is `test_matches_stage6_gate_with_override_off`, which asserts
that Gate6B reproduces the Stage 6 gate exactly across every base action and
request state while the override policy is off. That is what licenses
reimplementing `decide` rather than wrapping it.
"""
from __future__ import annotations

import base64
import dataclasses
import itertools
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ot_stage6_governance import (ACTIONS as BASE_ACTIONS, Approval, Gate, Limits,
                                  Request, canonical_bytes)
from stage6b_governance import (ACTIONS_6B, GOV_POL_OVERRIDE_VERIFIED, Gate6B,
                                ISOLATING, SCOPED_ACTIONS)

TARGET = "simulated-port:tank-1"


class Stage6BGate(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        pub = self.key.public_key().public_bytes(serialization.Encoding.Raw,
                                                 serialization.PublicFormat.Raw)
        self.keys = {"operator": pub}
        self.limits = Limits(120.0, 40.0)
        self.req = Request(TARGET, "isolate_and_restart", "alert-1", "VERIFIED",
                           100.0, 105.0, 10.0, 0.0, False, True)

    def gate(self, cls=Gate6B, **kw):
        return cls(frozenset({TARGET}), dict(self.keys), self.limits, **kw)

    def approval(self, req, nonce="n1"):
        p = {"target": req.target, "action": req.action, "evidence_id": req.evidence_id,
             "issued_at_s": req.now_s - 1.0, "expires_at_s": req.now_s + 60.0,
             "nonce": nonce, "approver": "simulated-operator-fixture"}
        return Approval("operator", p, base64.b64encode(self.key.sign(canonical_bytes(p))).decode())

    # --- equivalence with the frozen Stage 6 gate -------------------------------

    def test_matches_stage6_gate_with_override_off(self):
        states = itertools.product(
            sorted(BASE_ACTIONS),
            (False, True),                       # planned_cargo_change
            ("VERIFIED", "INDETERMINATE"),       # evidence_status
            (True, False),                       # evidence_source_registered
        )
        for action, cargo, status, registered in states:
            req = dataclasses.replace(self.req, action=action, planned_cargo_change=cargo,
                                      evidence_status=status, evidence_source_registered=registered)
            a = self.gate(Gate).decide(req, self.approval(req))
            b = self.gate(Gate6B).decide(req, self.approval(req))
            self.assertEqual(dataclasses.astuple(a), dataclasses.astuple(b),
                             f"diverged on {action} cargo={cargo} {status} registered={registered}")

    def test_base_catalog_is_a_subset(self):
        self.assertTrue(BASE_ACTIONS < ACTIONS_6B)
        self.assertEqual(ACTIONS_6B - BASE_ACTIONS, SCOPED_ACTIONS)

    # --- the new actions -------------------------------------------------------

    def test_scoped_actions_are_admitted_like_isolate_and_restart(self):
        for action in sorted(SCOPED_ACTIONS):
            req = dataclasses.replace(self.req, action=action)
            d = self.gate().decide(req, self.approval(req))
            self.assertTrue(d.admitted, action)
            self.assertEqual(d.action, action)
            self.assertEqual(d.code, "ADMITTED")

    def test_scoped_actions_require_a_signed_approval(self):
        for action in sorted(SCOPED_ACTIONS):
            req = dataclasses.replace(self.req, action=action)
            self.assertEqual(self.gate().decide(req, None).code,
                             "SIGNED_APPROVAL_REQUIRED_OR_INVALID")

    def test_scoped_actions_are_isolating_so_the_cargo_rule_applies(self):
        for action in sorted(SCOPED_ACTIONS):
            self.assertIn(action, ISOLATING)
            req = dataclasses.replace(self.req, action=action, planned_cargo_change=True)
            self.assertEqual(self.gate().decide(req, self.approval(req)).code,
                             "PLANNED_MAINTENANCE_CONFLICT")

    def test_unknown_action_still_rejected(self):
        req = dataclasses.replace(self.req, action="restore_golden_program")
        self.assertEqual(self.gate().decide(req, self.approval(req)).code, "ACTION_OUTSIDE_CATALOG")

    # --- the override policy ---------------------------------------------------

    def test_override_permits_isolation_during_a_cargo_change(self):
        g = self.gate(policy=GOV_POL_OVERRIDE_VERIFIED)
        req = dataclasses.replace(self.req, planned_cargo_change=True)
        d = g.decide(req, self.approval(req))
        self.assertTrue(d.admitted)
        self.assertEqual(d.code, "ADMITTED")
        self.assertEqual(len(g.overrides_applied), 1)
        self.assertEqual(g.overrides_applied[0]["rule"], GOV_POL_OVERRIDE_VERIFIED)

    def test_override_does_not_bypass_verification(self):
        """The override's precondition is verified evidence, so it must not fire
        on an unverified alert even when a cargo change is scheduled."""
        g = self.gate(policy=GOV_POL_OVERRIDE_VERIFIED)
        req = dataclasses.replace(self.req, planned_cargo_change=True,
                                  evidence_status="INDETERMINATE")
        d = g.decide(req, self.approval(req))
        self.assertFalse(d.admitted)
        self.assertEqual(d.code, "UNVERIFIED_OR_UNTRUSTED_DETECTION")
        self.assertEqual(g.overrides_applied, [])

    def test_override_does_not_bypass_approval_or_budget(self):
        g = self.gate(policy=GOV_POL_OVERRIDE_VERIFIED)
        req = dataclasses.replace(self.req, planned_cargo_change=True)
        self.assertEqual(g.decide(req, None).code, "SIGNED_APPROVAL_REQUIRED_OR_INVALID")
        over = dataclasses.replace(req, predicted_lost_flow_m3=10_000.0)
        self.assertEqual(g.decide(over, self.approval(over)).code, "PREDICTED_SERVICE_BUDGET_BREACH")

    def test_override_records_nothing_when_no_cargo_change(self):
        g = self.gate(policy=GOV_POL_OVERRIDE_VERIFIED)
        g.decide(self.req, self.approval(self.req))
        self.assertEqual(g.overrides_applied, [])

    def test_approval_nonce_is_not_consumed_by_a_cargo_refusal(self):
        """A refusal must leave the nonce reusable, or the override arm and the
        as-configured arm would not be comparable on the same fixture."""
        g = self.gate()
        req = dataclasses.replace(self.req, planned_cargo_change=True)
        self.assertEqual(g.decide(req, self.approval(req)).code, "PLANNED_MAINTENANCE_CONFLICT")
        self.assertEqual(g.consumed_approval_nonces, set())
        ok = self.gate(policy=GOV_POL_OVERRIDE_VERIFIED).decide(req, self.approval(req))
        self.assertTrue(ok.admitted)


if __name__ == "__main__":
    unittest.main()
