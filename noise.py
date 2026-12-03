"""Deterministic measurement noise. A reading's noise depends only on the configuration, the
channel and the process time, so it is identical whichever thread reads it and in every
replay of the same arm. Configurations without a "noise" entry get none (stages 1 and 2)."""
from __future__ import annotations

import hashlib
import random


def gauss(cfg: dict, channel: str, t: float) -> float:
    sigma = cfg.get("noise", {}).get(channel.split(":")[0], 0.0)
    if not sigma:
        return 0.0
    h = hashlib.sha256(f"{cfg['configuration_id']}|{channel}|{round(t, 1)}".encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big")).gauss(0.0, sigma)
