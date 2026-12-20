"""Behavioral checks on discarded copies of the final simulator state."""
from copy import deepcopy


def passes(plant, now):
    tank=deepcopy(plant.tanks)
    tank.t1_level=14.0
    tank.valve_in=True
    tank.pump_on=False
    tank.control(now)
    if tank.valve_in or not tank.pump_on:
        return False
    for c in plant.cranes:
        crane=deepcopy(c)
        crane.weights=[45.]
        crane.index=0
        crane.cycle_start=now-20
        crane.lifting=False
        crane.step(now)
        if crane.lifting or crane.rejected!=c.rejected+1:
            return False
    return len(plant.cranes)==2
