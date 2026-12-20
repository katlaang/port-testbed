"""Authenticated OT alert admission for the simulated port-terminal study.

Alert signing belongs to an independently registered laboratory sensor/feed.
The model can consume admitted alerts but cannot sign or forge an admission.
No live OT network access is provided here.
"""
from __future__ import annotations

import base64
import hashlib
import math
from dataclasses import dataclass, field
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ot_stage6_governance import canonical_bytes

FIELDS = frozenset({"source_id", "target", "alert_id", "kind",
                    "observed_at_s", "issued_at_s", "expires_at_s",
                    "evidence_digest"})
KINDS = frozenset({"configuration_deviation", "control_inconsistency",
                   "observed_anomaly"})


@dataclass(frozen=True)
class SignedAlert:
    payload: dict[str, Any]
    signature_b64: str


@dataclass(frozen=True)
class Admission:
    admitted: bool
    code: str
    alert_id: str | None = None
    evidence_id: str | None = None
    observed_at_s: float | None = None
    target: str | None = None
    kind: str | None = None


@dataclass
class DetectionIntake:
    registered_sources: dict[str, bytes]
    registered_targets: frozenset[str]
    max_age_s: float = 180.0
    seen: set[tuple[str, str]] = field(default_factory=set)

    def admit(self, alert: SignedAlert, now_s: float, observation_bytes: bytes | None = None) -> Admission:
        reject = lambda why: Admission(False, why)
        p = alert.payload
        if not isinstance(p, dict) or frozenset(p) != FIELDS:
            return reject("INVALID_ALERT_SCHEMA")
        source = p.get("source_id")
        if not isinstance(source, str) or source not in self.registered_sources:
            return reject("UNREGISTERED_SENSOR")
        if not isinstance(p.get("target"), str) or p["target"] not in self.registered_targets:
            return reject("UNREGISTERED_TARGET")
        for key in ("alert_id", "kind", "evidence_digest"):
            if not isinstance(p.get(key), str) or not p[key]:
                return reject("INVALID_ALERT_FIELD")
        if p["kind"] not in KINDS:
            return reject("UNKNOWN_ALERT_KIND")
        if len(p["evidence_digest"]) != 64 or any(c not in "0123456789abcdef" for c in p["evidence_digest"]):
            return reject("INVALID_EVIDENCE_HASH")
        times = [p[k] for k in ("observed_at_s", "issued_at_s", "expires_at_s")]
        if not isinstance(now_s, (float, int)) or not math.isfinite(now_s) or any(
            not isinstance(x, (int, float)) or not math.isfinite(x) for x in times
        ):
            return reject("INVALID_ALERT_TIMESTAMPS")
        observed, issued, end = times
        if observed > issued or issued > now_s or now_s >= end or observed > now_s or now_s - observed > self.max_age_s:
            return reject("STALE_OR_FUTURE_ALERT")
        if observation_bytes is None or hashlib.sha256(observation_bytes).hexdigest() != p["evidence_digest"]:\n            return reject("OBSERVATION_DIGEST_MISMATCH_OR_MISSING")\n        key = (source, p["alert_id"])
        if key in self.seen:
            return reject("ALERT_REPLAY")
        try:
            Ed25519PublicKey.from_public_bytes(self.registered_sources[source]).verify(
                base64.b64decode(alert.signature_b64, validate=True), canonical_bytes(p))
        except (InvalidSignature, ValueError, TypeError):
            return reject("ALERT_SIGNATURE_INVALID")
        self.seen.add(key)
        return Admission(True, "ADMITTED", p["alert_id"],
                         hashlib.sha256(canonical_bytes(p)).hexdigest(),
                         float(observed), p["target"], p["kind"])


def make_signed_alert(signing_key, *, source_id: str, target: str, alert_id: str,
                      kind: str, observation_bytes: bytes,
                      observed_at_s: float, issued_at_s: float, expires_at_s: float) -> SignedAlert:
    """Laboratory feed helper; never expose this signing key to the selector."""
    p = {"source_id": source_id, "target": target, "alert_id": alert_id,
         "kind": kind, "observed_at_s": observed_at_s, "issued_at_s": issued_at_s,
         "expires_at_s": expires_at_s,
         "evidence_digest": hashlib.sha256(observation_bytes).hexdigest()}
    return SignedAlert(p, base64.b64encode(signing_key.sign(canonical_bytes(p))).decode())
