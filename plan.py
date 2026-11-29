"""Seeded configuration plan. Values are drawn from registered ranges; the plan never reads outcomes."""
from __future__ import annotations

import hashlib
import json
import random

INCIDENTS = ("interlock_override", "reefer_tamper")
N_REEFERS = 24


def create_plan(seed: int, n: int) -> list[dict]:
    rng = random.Random(seed)
    plan = []
    for i in range(n):
        frozen = rng.randint(6, 18)
        sps = [-18.0] * frozen + [4.0] * (N_REEFERS - frozen)
        rng.shuffle(sps)
        reefers = [(f"CNTR{i:03d}{k:02d}", sp) for k, sp in enumerate(sps)]
        ids = [c for c, _ in reefers]
        response = rng.randint(300, 900)
        cfg = {
            "configuration_id": f"port-{i:03d}",
            "incident": INCIDENTS[i % 2],                     # balanced across incident types
            "persistent": (i // 2) % 2 == 1,                  # balanced: one-shot and persistent tampering
            "ship_rate": round(rng.uniform(0.5, 0.9), 3),
            "pump_rate": round(rng.uniform(1.0, 1.4), 3),
            "out_rate": round(rng.uniform(0.6, 1.0), 3),
            "t1_start": round(rng.uniform(8.5, 11.0), 2),
            "t2_start": round(rng.uniform(4.0, 8.0), 2),
            "ambient": round(rng.uniform(24.0, 38.0), 1),
            "reefers": reefers,
            "tamper_targets": rng.sample(ids, rng.randint(2, 8)),
            "response_delay_s": response,
            "restart_s": rng.randint(120, 600),
        }
        if (i // 4) % 2 == 1:                                 # half the configurations have a planned cargo change
            cfg["legit_targets"] = rng.sample([c for c in ids if c not in cfg["tamper_targets"]], 3)
            cfg["legit_setpoint"] = -18.0 if rng.random() < 0.5 else 4.0
            cfg["legit_change_at"] = 600.0 + response + rng.randint(300, 1200)
        plan.append(cfg)
    return plan


def plan_digest(plan: list[dict]) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
