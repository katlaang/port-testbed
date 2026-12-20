"""Signed operations-only maintenance exception for the Stage 7 simulated reefer gateway.

The Stage 6 simulator lets a sender claim source='ops' in the MQTT message.
This new *laboratory* adapter refuses such spoofable claims. It does not
authenticate Modbus/OPC UA or establish production OT network security.

Only an operator-registered, signed, target/setpoint/permit/expiry-bound
operation may pass a blocked engineering path. Keys must be held outside any
learned policy or untrusted telemetry.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import json
import math
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from ot_stage6_governance import canonical_bytes

SIGNED_FIELDS = frozenset({
    "source", "target", "setpoint", "key_id", "permit_id",
    "nonce", "issued_at_s", "expires_at_s",
})
MAX_WINDOW_S = 120.0


@dataclass(frozen=True)
class MaintenancePermit:
    permit_id: str
    permitted_values: dict[str, float]
    valid_after_s: float
    valid_until_s: float


@dataclass(frozen=True)
class Authorization:
    allowed: bool
    code: str


@dataclass
class ReeferCommandAuthorizer:
    public_keys: dict[str, bytes]
    permits: dict[str, MaintenancePermit]
    seen_nonces: set[tuple[str, str]] = field(default_factory=set)

    def authorize(
        self, command: dict[str, Any], target: str, now_s: float,
        *, engineering_isolated: bool,
    ) -> Authorization:
        deny = lambda code: Authorization(False, code)
        if not isinstance(command, dict) or not isinstance(target, str) or not target:
            return deny("INVALID_COMMAND_OR_TARGET")
        if not isinstance(now_s, (int, float)) or not math.isfinite(now_s):
            return deny("INVALID_OBSERVATION_CLOCK")

        claimed = command.get("source")
        if claimed == "ews":
            return (deny("ENGINEERING_ISOLATED") if engineering_isolated
                    else Authorization(True, "REGISTERED_LAB_EWS"))
        if claimed != "ops":
            return deny("SOURCE_NOT_RECOGNIZED")
        if "signature_b64" not in command:
            return deny("UNSIGNED_OPERATIONS_CLAIM")
        payload = {k: v for k, v in command.items() if k != "signature_b64"}
        if frozenset(payload) != SIGNED_FIELDS:
            return deny("INVALID_SIGNED_OPS_SCHEMA")
        for key in ("source", "target", "key_id", "permit_id", "nonce"):
            if not isinstance(payload[key], str) or not payload[key]:
                return deny("INVALID_SIGNED_OPS_FIELD")
        if payload["target"] != target:
            return deny("TARGET_BINDING_MISMATCH")
        if (not isinstance(payload["setpoint"], (int, float)) or isinstance(payload["setpoint"], bool)
                or not math.isfinite(payload["setpoint"])):
            return deny("INVALID_SETPOINT")
        if (not all(isinstance(payload[key], (int, float)) and
                    not isinstance(payload[key], bool) and math.isfinite(payload[key])
                    for key in ("issued_at_s", "expires_at_s"))):
            return deny("INVALID_SIGNED_OPS_TIME")

        issued, expires = payload["issued_at_s"], payload["expires_at_s"]
        if (issued > now_s or not issued <= now_s < expires
                or expires - issued > MAX_WINDOW_S):
            return deny("EXPIRED_OR_FUTURE_COMMAND")
        permit = self.permits.get(payload["permit_id"])
        if permit is None or not permit.valid_after_s <= now_s < permit.valid_until_s:
            return deny("PERMIT_NOT_ACTIVE")
        if target not in permit.permitted_values or float(payload["setpoint"]) != float(permit.permitted_values[target]):
            return deny("TARGET_OR_VALUE_NOT_PERMITTED")
        key_id = payload["key_id"]
        if key_id not in self.public_keys:
            return deny("UNREGISTERED_OPERATOR_KEY")
        nonce_key = (key_id, payload["nonce"])
        if nonce_key in self.seen_nonces:
            return deny("OPERATION_REPLAY")
        try:
            Ed25519PublicKey.from_public_bytes(self.public_keys[key_id]).verify(
                base64.b64decode(command["signature_b64"], validate=True),
                canonical_bytes(payload),
            )
        except (InvalidSignature, ValueError, TypeError, KeyError):
            return deny("OPERATIONS_SIGNATURE_INVALID")
        # In-memory record is only safe for a single owned test process.
        # Production would need an atomic, durable, clustered replay ledger.
        self.seen_nonces.add(nonce_key)
        return Authorization(True, "SIGNED_PERMITTED_OPERATIONS_CHANGE")


def bind_authenticated_reefer_gateway(sim, authorizer: ReeferCommandAuthorizer):
    """Replace the Stage 7 simulator callback. Leave frozen Stage 6 untouched."""
    def on_message(_client, _userdata, message):
        target = message.topic.rsplit("/", 1)[-1]
        try:
            body = json.loads(message.payload)
            with sim.lock:
                decision = authorizer.authorize(
                    body, target, float(sim.process.t),
                    engineering_isolated=bool(sim.gateway.ews_blocked),
                )
                if decision.allowed:
                    sim.process.fleet.by_id(target).setpoint = float(body["setpoint"])
                sim.gateway.command_log.append({
                    "t": sim.process.t, "target": target,
                    "source_claim": body.get("source"), "accepted": decision.allowed,
                    "code": decision.code,
                })
        except (TypeError, ValueError, KeyError, StopIteration, UnicodeDecodeError):
            # Reject malformed commands without changing process state.
            return
    sim.gateway.client.on_message = on_message
