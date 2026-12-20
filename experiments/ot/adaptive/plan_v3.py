"""Stage 3 configuration plan: the stage 1 and 2 process plus two ship-to-shore cranes on OPC UA,
measurement noise, and three incident types. Factors are balanced by cycling through a seeded
shuffle of every combination of incident type, persistence and noise level; a planned cargo
change alternates. The plan never reads outcomes."""
from __future__ import annotations

import itertools
import random

from plan import N_REEFERS, plan_digest  # noqa: F401  (re-exported for the runners)

INCIDENTS_V3 = ("interlock_override", "reefer_tamper", "crane_overload_override")
NOISE_LEVELS = {
    "low": {"level_cm": 0.5, "flow_ls": 5.0, "temp_c": 0.1, "load_t": 0.1, "current_a": 5.0},
    "mid": {"level_cm": 1.0, "flow_ls": 10.0, "temp_c": 0.2, "load_t": 0.3, "current_a": 10.0},
    "high": {"level_cm": 2.0, "flow_ls": 20.0, "temp_c": 0.4, "load_t": 0.6, "current_a": 20.0},
}
CONTAINERS_PER_CRANE = 80


def crane_weights(rng: random.Random, p_over: float) -> list[float]:
    return [round(rng.uniform(42.0, 55.0), 1) if rng.random() < p_over else round(rng.uniform(8.0, 34.0), 1)
            for _ in range(CONTAINERS_PER_CRANE)]


def create_plan_v3(seed: int, n: int, prefix: str) -> list[dict]:
    rng = random.Random(seed)
    combos = list(itertools.product(INCIDENTS_V3, (False, True), tuple(NOISE_LEVELS)))
    order = []
    while len(order) < n:
        block = combos[:]
        rng.shuffle(block)
        order += block
    plan = []
    for i in range(n):
        incident, persistent, noise_level = order[i]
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
            "persistent": persistent,
            "noise_level": noise_level,
            "noise": NOISE_LEVELS[noise_level],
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
