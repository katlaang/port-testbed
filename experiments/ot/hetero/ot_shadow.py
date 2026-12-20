"""Offline controller-logic triage. No equipment or dispatch interfaces."""
from dataclasses import dataclass
from math import isfinite
from process import CRANE_RATED_T

MONITOR = "monitor_only"
RECOVER = "isolate_and_restart"


@dataclass(frozen=True)
class Sample:
    second: int
    level: float
    pumping: bool
    inlet: bool
    # Each crane reports measured load, hoist speed and motor current.
    cranes: tuple[tuple[float, float, float], ...]


def indicators(window, now):
    """Only use a complete five-minute history ending at the decision."""
    if len(window) != 61 or not isfinite(now):
        raise ValueError("incomplete window")
    pump, inlet, lifting, current = [], [], [], []
    for i, row in enumerate(window):
        if (row.second != now - 300 + 5*i or len(row.cranes) != 2
                or not isfinite(row.level) or type(row.pumping) is not bool
                or type(row.inlet) is not bool):
            raise ValueError("invalid sample")
        if not row.pumping:
            pump.append(row.level)
        if row.inlet:
            inlet.append(row.level)
        for load, speed, amps in row.cranes:
            if not all(map(isfinite, (load, speed, amps))):
                raise ValueError("invalid crane")
            if speed:
                lifting.append(load)
                current.append(amps)
    return (max(pump, default=0), sum(x > 11 for x in pump),
            max(inlet, default=0), max(lifting, default=0),
            max(current, default=0), sum(x > CRANE_RATED_T for x in lifting))


def evidence(window, sigma_level, sigma_load):
    """Relevant tank and hoist tests for enabled pumps and nominal settings."""
    return any((not s.pumping and s.level > 11.05 + 3*sigma_level)
               or (s.inlet and s.level >= 13.55 + 3*sigma_level)
               or (s.pumping and s.level < 7.95 - 3*sigma_level)
               or any(speed and load > CRANE_RATED_T + .5 + 3*sigma_load
                      for load, speed, _ in s.cranes) for s in window)


def propose(alert, planned, spoil_score):
    """Advisory only. The operator and policy gate still control recovery."""
    if alert is not True:
        return MONITOR, "no_alert"
    if planned is not False:
        return MONITOR, "escalate_maintenance"
    if spoil_score is None or not 0 <= spoil_score < .1:
        return MONITOR, "escalate_cargo_risk"
    return RECOVER, "request_approval"
