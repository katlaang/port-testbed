"""Stage 6B configurations: controller-logic tampering only, 24 configurations.

Deterministic from the registered seed. Never reads historical outcomes and
reuses no Stage 6 configuration identifier.

Three factors vary independently on top of the Stage 4 configuration shape:

* tampered target, balanced 12 tank controller against 12 cranes
* adversary re-download interval, drawn from 120 to 600 s rather than the fixed
  300 s constant the Stage 6 arm uses, so containment is not scored against a
  single race condition
* planned cargo change, in three levels

The cargo-change levels are `none`, `pending` and `completed`, refining the
protocol's wording of "inside the response window or straddling it". The
governance gate tests only whether a cargo change exists on the configuration,
not whether one is still outstanding at decision time, so a configuration whose
change has already completed is refused isolation with nothing left to protect.
Recording the level separately makes that inefficiency measurable without
altering the gate.
"""
from __future__ import annotations

import random

from plan import plan_digest  # noqa: F401  (re-exported for the runner)
from plan_v4 import create_plan_v4, LOGIC_INCIDENTS

PREFIX = "TS6B"
N = 24
T_INCIDENT = 600.0
CARGO_LEVELS = ("none", "pending", "completed")
TARGET_OF = {"plc_logic_tamper": "plc", "crane_logic_tamper": "cranes"}


def create_plan_6b(seed: int = 20261221, n: int = N, prefix: str = PREFIX) -> list[dict]:
    if n != N or prefix != PREFIX:
        raise ValueError("Registered Stage 6B design is 24 TS6B configurations")
    rng = random.Random(seed + 6011)
    base = create_plan_v4(seed, 120, prefix)
    by_incident: dict[str, list[dict]] = {k: [] for k in LOGIC_INCIDENTS}
    for cfg in base:
        bucket = by_incident.get(cfg["incident"])
        if bucket is not None and len(bucket) < n // 2:
            bucket.append(dict(cfg))
    if any(len(v) != n // 2 for v in by_incident.values()):
        raise RuntimeError("Logic incident families not balanced")

    chosen = [cfg for bucket in by_incident.values() for cfg in bucket]
    rng.shuffle(chosen)

    # Cargo level is assigned in equal eighths across the shuffled order so that
    # it is balanced against the tampered target by construction.
    levels = [CARGO_LEVELS[i % len(CARGO_LEVELS)] for i in range(n)]
    rng.shuffle(levels)

    for i, (cfg, level) in enumerate(zip(chosen, levels)):
        cfg["configuration_id"] = f"{prefix}-{i:03d}"
        cfg["simulated_operator_approval"] = True
        cfg["tamper_target"] = TARGET_OF[cfg["incident"]]
        cfg["reapply_s"] = float(rng.randint(120, 600))
        cfg["cargo_level"] = level
        t_resp = T_INCIDENT + cfg["response_delay_s"]
        for key in ("legit_targets", "legit_setpoint", "legit_change_at"):
            cfg.pop(key, None)
        if level != "none":
            ids = [c for c, _ in cfg["reefers"]]
            available = [c for c in ids if c not in cfg["tamper_targets"]]
            cfg["legit_targets"] = rng.sample(available, 3)
            cfg["legit_setpoint"] = -18.0 if rng.random() < 0.5 else 4.0
            if level == "pending":
                cfg["legit_change_at"] = float(t_resp + rng.randint(120, 600))
            else:
                cfg["legit_change_at"] = float(T_INCIDENT + rng.randint(60, max(120, cfg["response_delay_s"] - 60)))
        cfg["decision_at_s"] = float(t_resp)
    return chosen


def summary(plan: list[dict]) -> dict:
    out: dict[str, dict[str, int]] = {"target": {}, "cargo_level": {}, "incident": {}}
    for cfg in plan:
        for key in out:
            k = str(cfg["tamper_target"] if key == "target" else cfg[key])
            out[key][k] = out[key].get(k, 0) + 1
    return out


if __name__ == "__main__":
    import json
    plan = create_plan_6b()
    print(json.dumps(summary(plan), indent=2))
    print("plan_sha256", plan_digest(plan))
    for cfg in plan[:4]:
        print(f"  {cfg['configuration_id']} {cfg['incident']:20s} target={cfg['tamper_target']:6s} "
              f"cargo={cfg['cargo_level']:9s} reapply={cfg['reapply_s']:5.0f}s "
              f"restart={cfg['restart_s']:4d}s decision_at={cfg['decision_at_s']:6.0f}s "
              f"legit_at={cfg.get('legit_change_at')}")
