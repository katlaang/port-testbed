"""Deterministic, new Stage 6 configurations. Never reads historical outcomes.

24 independent feasibility configurations: 4 each from five incident
families and 4 deliberately injected false alerts without physical tampering.
This is a new engineering/pilot sample, not a powered superiority trial.
"""
from __future__ import annotations

import random
from plan import plan_digest
from plan_v4 import create_plan_v4, INCIDENTS_V4


def create_plan_v6(seed: int = 20261220, n: int = 24, prefix: str = "TS6") -> list[dict]:
    if n != 24 or prefix != "TS6":
        raise ValueError("Registered Stage 6 feasibility design is 24 TS6 configurations")
    base = create_plan_v4(seed, 30, prefix)
    chosen, extra = [], []
    counts = {incident: 0 for incident in INCIDENTS_V4}
    for cfg in base:
        k = cfg["incident"]
        if counts[k] < 4:
            chosen.append(dict(cfg))
            counts[k] += 1
        else:
            extra.append(dict(cfg))
    if len(chosen) != 20 or len(extra) < 4:
        raise RuntimeError("Incident families not balanced")
    for cfg in extra[:4]:
        cfg.update(incident="false_alarm", incident_class="false_alarm",
                   persistent=False, inject_false_alert=True)
        chosen.append(cfg)
    random.Random(seed + 449).shuffle(chosen)
    for i, cfg in enumerate(chosen):
        cfg["configuration_id"] = f"{prefix}-{i:03d}"
        # The simulated operator fixture is available in both compared arms;
        # this is not a genuine human approver.
        cfg["simulated_operator_approval"] = True
    return chosen
