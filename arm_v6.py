"""Stage 6 arm: a stage 4 incident arm or a stage 5 false-alarm arm, as the configuration says."""
from __future__ import annotations

from arm_v4 import ACTIONS_V4, run_arm_v4  # noqa: F401  (re-exported)
from arm_v5 import run_arm_v5


def run_arm_v6(cfg: dict, action: str, repeat: int, base_port: int, speed: float = 200.0) -> dict:
    if cfg["incident"] == "false_alarm":
        return run_arm_v5(cfg, action, repeat, base_port, speed)
    return run_arm_v4(cfg, action, repeat, base_port, speed)
