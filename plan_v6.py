"""Stage 6 configuration plan: an alert stream in which half the alerts are false.

Each plan holds equal numbers of incident and false-alarm configurations. Incident
configurations cycle through a seeded shuffle of every combination of the five stage 4 incident
types, persistence and noise level; false alarms are balanced across noise levels. A planned
cargo change alternates. The plan never reads outcomes."""
from __future__ import annotations

import itertools
import random

from plan import N_REEFERS, plan_digest  # noqa: F401  (re-exported for the runners)
from plan_v3 import NOISE_LEVELS, crane_weights
from plan_v4 import INCIDENTS_V4, LOGIC_INCIDENTS


def create_plan_v6(seed: int, n: int, prefix: str) -> list[dict]:
    if n % 2:
        raise ValueError("n must be even")
    rng = random.Random(seed)
    inc_combos = list(itertools.product(INCIDENTS_V4, (False, True), tuple(NOISE_LEVELS)))
    fa_combos = [("false_alarm", False, lvl) for lvl in NOISE_LEVELS]
    incidents, false_alarms = [], []
    while len(incidents) < n // 2:
        block = inc_combos[:]
        rng.shuffle(block)
        incidents += block
    while len(false_alarms) < n // 2:
        block = fa_combos[:]
        rng.shuffle(block)
        false_alarms += block
    order = incidents[: n // 2] + false_alarms[: n // 2]
    rng.shuffle(order)
    plan = []
    for i, (incident, persistent, noise_level) in enumerate(order):
        frozen = rng.randint(6, 18)
        sps = [-18.0] * frozen + [4.0] * (N_REEFERS - frozen)
        rng.shuffle(sps)
        reefers = [(f"{prefix}{i:03d}{k:02d}", sp) for k, sp in enumerate(sps)]
        ids = [c for c, _ in reefers]
        response = rng.randint(300, 900)
        p_over = round(rng.uniform(0.04, 0.10), 3)
        cfg = {
            "configuration_id": f"{prefix}-{i:03d}",
            "incident": incident,
            "incident_class": "false_alarm" if incident == "false_alarm" else ("logic" if incident in LOGIC_INCIDENTS else "configuration"),
            "persistent": persistent,
            "noise_level": noise_level,
            "noise": NOISE_LEVELS[noise_level],
            "crane_atomic_io": True,
            "ship_rate": round(rng.uniform(0.5, 0.9), 3),
            "pump_rate": round(rng.uniform(1.0, 1.4), 3),
            "out_rate": round(rng.uniform(0.6, 1.0), 3),
            "t1_start": round(rng.uniform(8.5, 11.0), 2),
            "t2_start": round(rng.uniform(4.0, 8.0), 2),
            "ambient": round(rng.uniform(24.0, 38.0), 1),
            "reefers": reefers,
            "cranes": [("STS1", crane_weights(rng, p_over)), ("STS2", crane_weights(rng, p_over))],
            "overweight_probability": p_over,
            "tamper_targets": rng.sample(ids, rng.randint(2, 8)),
            "response_delay_s": response,
            "restart_s": rng.randint(120, 600),
        }
        if i % 2 == 1:
            cfg["legit_targets"] = rng.sample([c for c in ids if c not in cfg["tamper_targets"]], 3)
            cfg["legit_setpoint"] = -18.0 if rng.random() < 0.5 else 4.0
            cfg["legit_change_at"] = 600.0 + response + rng.randint(300, 1200)
        plan.append(cfg)
    return plan
