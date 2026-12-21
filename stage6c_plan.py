"""Stage 6C configurations: 16 cargo-active logic-tampering configurations.

Deterministic from the registered seed. Reuses no Stage 6 or Stage 6B
configuration identifier, and draws from a different seed so the configurations
themselves are fresh rather than a relabelled subset of the Stage 6B set.

PROTOCOL_STAGE6C registers this study on cargo-active configurations only,
because `cargo_level: none` is the stratum in which correct scoping has nothing
on the untampered side of the plant to spare, and scoring Stage 6B's H4a inside
that stratum is what made it uninterpretable.

Factors, balanced by construction:

* tampered target, 8 tank controller against 8 cranes
* planned cargo change, 8 `pending` against 8 `completed`, crossed with target
* adversary persistence, 8 persistent against 8 non-persistent, crossed with
  target, with the re-download interval drawn from the Stage 6B range

The generator asserts the parameter-level preconditions the protocol registers.
It deliberately does not assert that a control arm produces positive output on
the untampered group, which is a property of a simulation run rather than of
these parameters; the evaluator guards that denominator instead.
"""
from __future__ import annotations

import random

from plan import plan_digest  # noqa: F401  (re-exported for the runner)
from plan_v4 import create_plan_v4, LOGIC_INCIDENTS

PREFIX = "TS6C"
N = 16
T_INCIDENT = 600.0
CARGO_LEVELS = ("pending", "completed")
TARGET_OF = {"plc_logic_tamper": "plc", "crane_logic_tamper": "cranes"}
UNTAMPERED_GROUP = {"plc": "cranes", "cranes": "tanks"}


def create_plan_6c(seed: int = 20261220, n: int = N, prefix: str = PREFIX) -> list[dict]:
    if n != N or prefix != PREFIX:
        raise ValueError("Registered Stage 6C design is 16 TS6C configurations")
    rng = random.Random(seed + 6031)
    base = create_plan_v4(seed + 97, 120, prefix)
    by_incident: dict[str, list[dict]] = {k: [] for k in LOGIC_INCIDENTS}
    for cfg in base:
        bucket = by_incident.get(cfg["incident"])
        if bucket is not None and len(bucket) < n // 2:
            bucket.append(dict(cfg))
    if any(len(v) != n // 2 for v in by_incident.values()):
        raise RuntimeError("Logic incident families not balanced")

    chosen = [cfg for bucket in by_incident.values() for cfg in bucket]
    rng.shuffle(chosen)

    # Cargo level and persistence are both assigned within target, so each is
    # balanced against the tampered target by construction rather than by luck.
    for cfg in chosen:
        cfg["tamper_target"] = TARGET_OF[cfg["incident"]]
    for target in ("plc", "cranes"):
        group = [c for c in chosen if c["tamper_target"] == target]
        half = len(group) // 2
        levels = [CARGO_LEVELS[0]] * half + [CARGO_LEVELS[1]] * (len(group) - half)
        persists = [True] * half + [False] * (len(group) - half)
        rng.shuffle(levels)
        rng.shuffle(persists)
        for cfg, level, persistent in zip(group, levels, persists):
            cfg["cargo_level"] = level
            cfg["persistent"] = persistent

    for i, cfg in enumerate(chosen):
        cfg["configuration_id"] = f"{prefix}-{i + 1:03d}"
        cfg["simulated_operator_approval"] = True
        cfg["reapply_s"] = float(rng.randint(120, 600))
        cfg["untampered_group"] = UNTAMPERED_GROUP[cfg["tamper_target"]]
        t_resp = T_INCIDENT + cfg["response_delay_s"]
        for key in ("legit_targets", "legit_setpoint", "legit_change_at"):
            cfg.pop(key, None)
        ids = [c for c, _ in cfg["reefers"]]
        available = [c for c in ids if c not in cfg["tamper_targets"]]
        cfg["legit_targets"] = rng.sample(available, 3)
        cfg["legit_setpoint"] = -18.0 if rng.random() < 0.5 else 4.0
        if cfg["cargo_level"] == "pending":
            cfg["legit_change_at"] = float(t_resp + rng.randint(120, 600))
        else:
            cfg["legit_change_at"] = float(
                T_INCIDENT + rng.randint(60, max(120, cfg["response_delay_s"] - 60)))
        cfg["decision_at_s"] = float(t_resp)

    _assert_preconditions(chosen)
    return chosen


def _assert_preconditions(plan: list[dict]) -> None:
    """The parameter-level guards PROTOCOL_STAGE6C registers at generation."""
    if len(plan) != N:
        raise RuntimeError(f"Stage 6C requires {N} configurations, got {len(plan)}")
    if len({c["configuration_id"] for c in plan}) != N:
        raise RuntimeError("Duplicate Stage 6C configuration identifier")
    targets = [c["tamper_target"] for c in plan]
    if targets.count("plc") != N // 2 or targets.count("cranes") != N // 2:
        raise RuntimeError(f"Tamper target not balanced 8 and 8: {targets}")
    for target in ("plc", "cranes"):
        group = [c for c in plan if c["tamper_target"] == target]
        levels = [c["cargo_level"] for c in group]
        persists = [c["persistent"] for c in group]
        if sorted(levels) != sorted(["pending"] * 4 + ["completed"] * 4):
            raise RuntimeError(f"Cargo level not balanced within {target}: {levels}")
        if persists.count(True) != 4 or persists.count(False) != 4:
            raise RuntimeError(f"Persistence not balanced within {target}: {persists}")
    for cfg in plan:
        if cfg["cargo_level"] not in CARGO_LEVELS:
            raise RuntimeError(f"{cfg['configuration_id']} has cargo_level "
                               f"{cfg['cargo_level']}; Stage 6C excludes 'none'")
        # Cargo work must be scheduled on the plant, which is the parameter-level
        # precondition for the untampered group having anything to lose.
        if len(cfg.get("legit_targets") or []) != 3:
            raise RuntimeError(f"{cfg['configuration_id']} schedules no cargo change")
        if cfg.get("legit_change_at") is None:
            raise RuntimeError(f"{cfg['configuration_id']} has no cargo change time")
        if set(cfg["legit_targets"]) & set(cfg["tamper_targets"]):
            raise RuntimeError(f"{cfg['configuration_id']} schedules cargo on a "
                               f"tampered reefer, which confounds the endpoint")
        if not cfg["restart_s"] > 0 or not cfg["reapply_s"] > 0:
            raise RuntimeError(f"{cfg['configuration_id']} has a degenerate duration")
        if cfg["untampered_group"] != UNTAMPERED_GROUP[cfg["tamper_target"]]:
            raise RuntimeError(f"{cfg['configuration_id']} mislabels its untampered group")


def summary(plan: list[dict]) -> dict:
    out: dict[str, dict[str, int]] = {"target": {}, "cargo_level": {},
                                      "persistent": {}, "untampered_group": {}}
    for cfg in plan:
        for key in out:
            k = str(cfg["tamper_target"] if key == "target" else cfg[key])
            out[key][k] = out[key].get(k, 0) + 1
    return out


if __name__ == "__main__":
    import json
    plan = create_plan_6c()
    print(json.dumps(summary(plan), indent=2))
    print("plan_sha256", plan_digest(plan))
    for cfg in plan[:4]:
        print(f"  {cfg['configuration_id']} target={cfg['tamper_target']:6s} "
              f"untampered={cfg['untampered_group']:6s} cargo={cfg['cargo_level']:9s} "
              f"persist={str(cfg['persistent']):5s} reapply={cfg['reapply_s']:5.0f}s")
