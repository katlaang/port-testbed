"""Stage 4 process additions: controller logic that an attacker can replace.

The stage 1 to 3 process models are unchanged. Stage 4 swaps the tank-farm controller and the
crane controllers for subclasses that carry a `logic_tampered` flag. While it is set, the running
program ignores its configuration: the tank-farm program keeps the ship valve open at any level
and never starts the transfer pump; the crane program lifts whatever is on the spreader. The
configuration values themselves (trip level, pump enable, overload limit) are untouched, so
every configuration read-back still shows its golden value, and restoring the configuration
changes nothing. Only reloading the approved program (a controller restart) clears the flag.
"""
from __future__ import annotations

from dataclasses import dataclass, fields

from process import Crane, PortProcess, TankFarm


@dataclass
class TankFarmV4(TankFarm):
    logic_tampered: bool = False

    def control(self, t: float) -> None:
        if not self.logic_tampered or t < self.halted_until:
            super().control(t)
            return
        self.valve_out = True
        self.valve_in = True        # high-high interlock removed from the running program
        self.pump_on = False        # transfer pump never started


@dataclass
class CraneV4(Crane):
    logic_tampered: bool = False

    def step(self, t: float) -> None:
        if not self.logic_tampered:
            super().step(t)
            return
        limit = self.overload_limit_t
        self.overload_limit_t = float("inf")     # overload check removed from the running program
        try:
            super().step(t)
        finally:
            self.overload_limit_t = limit


def _copy_as(cls, obj):
    return cls(**{f.name: getattr(obj, f.name) for f in fields(obj)})


def upgrade(process: PortProcess) -> PortProcess:
    """Replace the controllers of a freshly built process with their stage 4 versions."""
    process.tanks = _copy_as(TankFarmV4, process.tanks)
    process.cranes[:] = [_copy_as(CraneV4, c) for c in process.cranes]
    return process


def logic_state(process: PortProcess) -> dict:
    return {"tank_logic_tampered": bool(process.tanks.logic_tampered),
            "crane_logic_tampered": {c.crane_id: bool(c.logic_tampered) for c in process.cranes}}
