"""Observed-telemetry OT anomaly intake with signed, registered sensor events.

This detector is deliberately a deterministic *baseline*, not an AI result.
It sees pre-response Modbus/MQTT/OPC UA observations only. The injected
false-alarm condition is logged separately from detector-generated events.
"""
from __future__ import annotations

import json

from features_v3 import normalize_v3
from rules_v4 import logic_violations, rule_v3
from train_v3 import features_of
from ot_stage6_detection import make_signed_alert


def observed_finding(pre_action: dict, cfg: dict) -> tuple[str | None, dict | None, list[str]]:
    """No access to the true incident label, actuator state, or oracle."""
    feat = features_of(pre_action, cfg)
    if feat is None:
        return None, None, []
    violations = logic_violations(pre_action, cfg)
    deviation = rule_v3(feat)
    if violations:
        return "control_inconsistency", feat, violations
    if deviation != "monitor_only":
        return "configuration_deviation", feat, []
    return None, feat, []


def sign_sensor_event(signing_key, *, config_id: str, repeat: int, target: str,
                      pre_action: dict, kind: str, observed_at_s: float,
                      source_id: str = "simulated-ot-observer"):
    # Raw observation digest, not the model's summarized interpretation.
    evidence = json.dumps(pre_action, sort_keys=True, separators=(",", ":"), default=str).encode()
    return make_signed_alert(signing_key, source_id=source_id, target=target,
                             alert_id=f"{config_id}-{repeat}-{kind}-{observed_at_s:.1f}",
                             kind=kind, observation_bytes=evidence,
                             observed_at_s=observed_at_s,
                             issued_at_s=observed_at_s, expires_at_s=observed_at_s + 120.0)
