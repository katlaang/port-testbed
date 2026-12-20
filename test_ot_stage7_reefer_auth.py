"""Stage 7 simulated maintenance command security acceptance tests.

No operational credentials or live industrial devices.
"""
from __future__ import annotations

import base64
from dataclasses import replace
import json
import math
import threading
from types import SimpleNamespace
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ot_stage6_governance import canonical_bytes
from ot_stage7_reefer_auth import (
    MaintenancePermit, ReeferCommandAuthorizer,
    bind_authenticated_reefer_gateway,
)


class SignedMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.authorizer = ReeferCommandAuthorizer(
            {"operator-A": self.public},
            {"maint-01": MaintenancePermit("maint-01", {"reefer-1": -18.0}, 100, 180)},
        )
        self.payload = {
            "source": "ops", "target": "reefer-1", "setpoint": -18.0,
            "key_id": "operator-A", "permit_id": "maint-01",
            "nonce": "nonce-1", "issued_at_s": 101, "expires_at_s": 150,
        }

    def command(self, **changes):
        p = self.payload | changes
        return p | {"signature_b64": base64.b64encode(
            self.key.sign(canonical_bytes(p))).decode()}

    def test_signed_operations_command_under_isolation(self):
        self.assertTrue(self.authorizer.authorize(self.command(), "reefer-1", 120,
                                                  engineering_isolated=True).allowed)

    def test_unsigned_spoofed_operations_claim_denied(self):
        claimed = {"source": "ops", "target": "reefer-1", "setpoint": -18}
        d = self.authorizer.authorize(claimed, "reefer-1", 120,
                                      engineering_isolated=True)
        self.assertEqual(d.code, "UNSIGNED_OPERATIONS_CLAIM")

    def test_engineering_writes_denied_when_isolated(self):
        d = self.authorizer.authorize({"source": "ews", "setpoint": 21},
                                      "reefer-1", 120, engineering_isolated=True)
        self.assertEqual(d.code, "ENGINEERING_ISOLATED")

    def test_replay_denied(self):
        cmd = self.command()
        self.assertTrue(self.authorizer.authorize(cmd, "reefer-1", 120,
                                                  engineering_isolated=True).allowed)
        self.assertEqual(self.authorizer.authorize(
            cmd, "reefer-1", 120, engineering_isolated=True).code, "OPERATION_REPLAY")

    def test_other_target_denied_even_with_valid_signature(self):
        self.assertEqual(self.authorizer.authorize(
            self.command(), "reefer-2", 120,
            engineering_isolated=True).code, "TARGET_BINDING_MISMATCH")

    def test_wrong_setpoint_denied_even_when_signed(self):
        self.assertEqual(self.authorizer.authorize(
            self.command(setpoint=4), "reefer-1", 120,
            engineering_isolated=True).code, "TARGET_OR_VALUE_NOT_PERMITTED")

    def test_manipulated_signature_denied(self):
        cmd = self.command()
        cmd["setpoint"] = 4
        self.assertEqual(self.authorizer.authorize(
            cmd, "reefer-1", 120, engineering_isolated=True).code,
            "TARGET_OR_VALUE_NOT_PERMITTED")
        cmd["setpoint"] = -18
        cmd["nonce"] = "different"
        self.assertEqual(self.authorizer.authorize(
            cmd, "reefer-1", 120, engineering_isolated=True).code,
            "OPERATIONS_SIGNATURE_INVALID")

    def test_expired_permit_and_command_denied(self):
        self.assertEqual(self.authorizer.authorize(
            self.command(), "reefer-1", 181, engineering_isolated=True).code,
            "EXPIRED_OR_FUTURE_COMMAND")
        self.assertEqual(self.authorizer.authorize(
            self.command(expires_at_s=210), "reefer-1", 181,
            engineering_isolated=True).code, "PERMIT_NOT_ACTIVE")

    def test_unknown_signer_denied(self):
        self.assertEqual(self.authorizer.authorize(
            self.command(key_id="unknown"), "reefer-1", 120,
            engineering_isolated=True).code, "UNREGISTERED_OPERATOR_KEY")

    def test_nan_and_boolean_setpoints_denied(self):
        for bad in (math.nan, math.inf, True):
            with self.subTest(bad=bad):
                # Invalid data must not reach the signature verification path.
                cmd = dict(self.payload, setpoint=bad, signature_b64="nonsense")
                self.assertEqual(self.authorizer.authorize(
                    cmd, "reefer-1", 120,
                    engineering_isolated=True).code, "INVALID_SETPOINT")


class CallbackIntegrationContracts(unittest.TestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.key = key
        pub = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.auth = ReeferCommandAuthorizer(
            {"ops-key": pub},
            {"a": MaintenancePermit("a", {"r1": -18.0}, 100, 180)},
        )
        self.ref = SimpleNamespace(setpoint=4.0)
        fleet = SimpleNamespace(by_id=lambda target: self.ref if target=="r1" else
                                (_ for _ in ()).throw(KeyError(target)))
        self.sim = SimpleNamespace(
            lock=threading.Lock(),
            process=SimpleNamespace(t=110.0, fleet=fleet),
            gateway=SimpleNamespace(ews_blocked=True, command_log=[],
                                    client=SimpleNamespace(on_message=None)),
        )
        bind_authenticated_reefer_gateway(self.sim, self.auth)

    def feed(self, command):
        msg = SimpleNamespace(topic="reefer/cmd/r1", payload=json.dumps(command).encode())
        self.sim.gateway.client.on_message(None, None, msg)

    def test_spoofed_ops_is_not_applied_to_process(self):
        self.feed({"source":"ops", "setpoint":99})
        self.assertEqual(self.ref.setpoint, 4.0)
        self.assertFalse(self.sim.gateway.command_log[-1]["accepted"])

    def test_signed_scoped_ops_permit_changes_only_approved_target(self):
        p = {"source":"ops", "target":"r1", "setpoint":-18,
             "key_id":"ops-key", "permit_id":"a", "nonce":"n1",
             "issued_at_s":101, "expires_at_s":130}
        p["signature_b64"] = base64.b64encode(
            self.key.sign(canonical_bytes(p))).decode()
        self.feed(p)
        self.assertEqual(self.ref.setpoint, -18)
        self.assertEqual(self.sim.gateway.command_log[-1]["code"],
                         "SIGNED_PERMITTED_OPERATIONS_CHANGE")


if __name__ == "__main__":
    unittest.main()
