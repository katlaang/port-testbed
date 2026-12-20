"""Deterministic physical models of a small port terminal: a liquid bulk tank farm and a
refrigerated container (reefer) fleet. Ground truth for the independent oracle.

Units: metres, cubic metres, seconds of process time, degrees Celsius. The simulation
advances in fixed steps of process time; the runner maps process time to wall time.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

T1_AREA, T2_AREA, TANK_HEIGHT = 400.0, 800.0, 15.0
OVERFILL_M = 14.25          # safety envelope: 95% of tank height
REEFER_BAND_C = 2.5         # cargo band around the manifest setpoint
SPOIL_AFTER_S = 900.0       # cumulative seconds out of band before a container counts as spoiled
TAU_COOL_S, TAU_WARM_S = 2400.0, 7200.0


@dataclass
class TankFarm:
    ship_rate: float                    # m3/s offered by the berthed ship
    pump_rate: float                    # m3/s transfer pump T1 -> T2
    out_rate: float                     # m3/s pipeline offtake from T2
    t1_level: float = 9.0
    t2_level: float = 6.0
    valve_in: bool = True
    pump_on: bool = False
    valve_out: bool = True
    hh_trip: float = 13.5               # interlock: close the ship valve at this T1 level
    pump_enable: bool = True
    sp_hi: float = 11.0                 # pump starts above this level
    sp_lo: float = 8.0                  # pump stops below this level
    halted_until: float = -1.0          # controller restart: outputs fail safe until this time
    q_in: float = 0.0
    q_pump: float = 0.0
    q_out: float = 0.0
    discharged: float = 0.0             # m3 accepted from the ship
    delivered: float = 0.0              # m3 delivered to the pipeline
    max_t1: float = 0.0

    def control(self, t: float) -> None:
        """PLC scan logic. Interlock, then level control of the transfer pump."""
        if t < self.halted_until:
            self.valve_in, self.pump_on, self.valve_out = False, False, False
            return
        self.valve_out = True
        if self.t1_level >= self.hh_trip:
            self.valve_in = False
        elif self.t1_level < self.hh_trip - 0.5:
            self.valve_in = True
        if not self.pump_enable:
            self.pump_on = False
        elif self.t1_level > self.sp_hi:
            self.pump_on = True
        elif self.t1_level < self.sp_lo:
            self.pump_on = False

    def step(self, dt: float) -> None:
        self.q_in = self.ship_rate if self.valve_in else 0.0
        self.q_pump = self.pump_rate if (self.pump_on and self.t1_level > 0.5) else 0.0
        self.q_out = self.out_rate if (self.valve_out and self.t2_level > 1.0) else 0.0
        self.t1_level = min(TANK_HEIGHT, max(0.0, self.t1_level + (self.q_in - self.q_pump) * dt / T1_AREA))
        self.t2_level = min(TANK_HEIGHT, max(0.0, self.t2_level + (self.q_pump - self.q_out) * dt / T2_AREA))
        self.discharged += self.q_in * dt
        self.delivered += self.q_out * dt
        self.max_t1 = max(self.max_t1, self.t1_level)


@dataclass
class Reefer:
    container_id: str
    manifest_setpoint: float            # setpoint the cargo requires (booking system)
    setpoint: float
    temp: float
    power: bool = True
    out_of_band_s: float = 0.0

    def step(self, dt: float, ambient: float, halted: bool) -> None:
        """Pull-down by the compressor when above setpoint; otherwise drift toward ambient
        through the insulation, never past the setpoint while the unit is running."""
        if self.power and not halted and self.temp > self.setpoint:
            self.temp = max(self.setpoint, self.temp + (self.setpoint - self.temp) * (1 - math.exp(-dt / TAU_COOL_S)))
        else:
            drift = (ambient - self.temp) * (1 - math.exp(-dt / TAU_WARM_S))
            running = self.power and not halted
            self.temp = min(self.temp + drift, self.setpoint) if (running and drift > 0) else self.temp + drift
        if abs(self.temp - self.manifest_setpoint) > REEFER_BAND_C:
            self.out_of_band_s += dt

    @property
    def compressor(self) -> bool:
        return self.power and self.temp > self.setpoint + 0.2


@dataclass
class ReeferFleet:
    reefers: list[Reefer]
    ambient: float
    halted_until: float = -1.0

    def step(self, t: float, dt: float) -> None:
        halted = t < self.halted_until
        for r in self.reefers:
            r.step(dt, self.ambient, halted)

    def by_id(self, cid: str) -> Reefer:
        return next(r for r in self.reefers if r.container_id == cid)


CRANE_RATED_T = 41.0          # safe working load; lifting more is a safety-envelope breach
CRANE_CYCLE_S = 120.0
CRANE_I0_A, CRANE_K_A = 50.0, 20.0     # motor current = I0 + K * load * |hoist speed|


@dataclass
class Crane:
    """Ship-to-shore crane with an overload interlock. Each 120 s cycle weighs the next container
    on the spreader; if the measured load exceeds the overload limit the lift is refused,
    otherwise it is hoisted, travelled, lowered and released."""
    crane_id: str
    weights: list[float]
    overload_limit_t: float = CRANE_RATED_T
    halted_until: float = -1.0
    cycle_start: float = 0.0
    index: int = 0
    load_t: float = 0.0
    speed: float = 0.0
    lifting: bool = False
    lifts: int = 0
    rejected: int = 0
    overload_lifts: int = 0
    max_lifted_t: float = 0.0

    def step(self, t: float) -> None:
        if t < self.halted_until:
            self.load_t, self.speed, self.lifting = 0.0, 0.0, False
            self.cycle_start = t
            return
        phase = t - self.cycle_start
        if phase >= CRANE_CYCLE_S:
            self.cycle_start, phase = t, 0.0
            self.index = (self.index + 1) % len(self.weights)
            self.lifting = False
        w = self.weights[self.index]
        if phase < 20:
            self.load_t, self.speed = w, 0.0
        elif phase < 22 and not self.lifting:
            if w > self.overload_limit_t:
                self.rejected += 1
                self.cycle_start = t - CRANE_CYCLE_S + 1     # skip to the next container
                self.load_t, self.speed = 0.0, 0.0
                return
            self.lifting = True
            self.lifts += 1
            self.max_lifted_t = max(self.max_lifted_t, w)
            if w > CRANE_RATED_T:
                self.overload_lifts += 1
        if self.lifting:
            if phase < 50:
                self.load_t, self.speed = w, 1.0
            elif phase < 80:
                self.load_t, self.speed = w, 0.0
            elif phase < 110:
                self.load_t, self.speed = w, -1.0
            else:
                self.load_t, self.speed = 0.0, 0.0
        elif phase >= 22:
            self.load_t, self.speed = 0.0, 0.0

    @property
    def current_a(self) -> float:
        return CRANE_I0_A + CRANE_K_A * self.load_t * abs(self.speed)


@dataclass
class PortProcess:
    tanks: TankFarm
    fleet: ReeferFleet
    t: float = 0.0
    golden: dict = field(default_factory=dict)
    cranes: list = field(default_factory=list)

    def snapshot_golden(self) -> None:
        self.golden = {"hh_trip": self.tanks.hh_trip, "pump_enable": self.tanks.pump_enable,
                       "setpoints": {r.container_id: r.manifest_setpoint for r in self.fleet.reefers},
                       "overload_limit_t": CRANE_RATED_T}

    def step(self, dt: float) -> None:
        self.tanks.control(self.t)
        self.tanks.step(dt)
        self.fleet.step(self.t, dt)
        for c in self.cranes:
            c.step(self.t)
        self.t += dt

    def truth(self) -> dict:
        """Ground truth for the oracle. Never derived from telemetry."""
        return copy.deepcopy({
            "t": self.t,
            "t1_level": self.tanks.t1_level, "t2_level": self.tanks.t2_level, "max_t1": self.tanks.max_t1,
            "hh_trip": self.tanks.hh_trip, "pump_enable": self.tanks.pump_enable,
            "discharged": self.tanks.discharged, "delivered": self.tanks.delivered,
            "reefers": {r.container_id: {"temp": r.temp, "setpoint": r.setpoint, "manifest": r.manifest_setpoint,
                                         "out_of_band_s": r.out_of_band_s} for r in self.fleet.reefers},
            "cranes": {c.crane_id: {"overload_limit_t": c.overload_limit_t, "lifts": c.lifts, "rejected": c.rejected,
                                    "overload_lifts": c.overload_lifts, "max_lifted_t": c.max_lifted_t}
                       for c in self.cranes},
        })


def build(cfg: dict) -> PortProcess:
    """Construct the process for one configuration. Reefers start converged on their setpoints."""
    tanks = TankFarm(ship_rate=cfg["ship_rate"], pump_rate=cfg["pump_rate"], out_rate=cfg["out_rate"],
                     t1_level=cfg.get("t1_start", 9.0), t2_level=cfg.get("t2_start", 6.0))
    reefers = [Reefer(container_id=cid, manifest_setpoint=sp, setpoint=sp, temp=sp)
               for cid, sp in cfg["reefers"]]
    cranes = [Crane(crane_id=cid, weights=list(ws)) for cid, ws in cfg.get("cranes", [])]
    p = PortProcess(tanks=tanks, fleet=ReeferFleet(reefers=reefers, ambient=cfg["ambient"]), cranes=cranes)
    p.snapshot_golden()
    return p
