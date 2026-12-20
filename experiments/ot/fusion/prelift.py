"""Simulation-only hazard forecast and pre-motion decision boundary."""
from copy import copy
import math
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from process import Crane


def features(values):
    if len(values)!=4 or not all(math.isfinite(x) for x in values):
        raise ValueError("four finite measurements required")
    return (sum(values)/4, min(values), max(values))


def train():
    rng=np.random.default_rng(78207)
    tonnes=rng.uniform(8,55,16000)
    sigmas=rng.choice([.1,.3,.6],(len(tonnes),1))
    observations=tonnes[:,None]+rng.normal(size=(len(tonnes),4))*sigmas
    model=RandomForestClassifier(n_estimators=80,min_samples_leaf=5,random_state=78207)
    return model.fit([features(v) for v in observations],tonnes>41)


def commit(c,t,hazard,enabled=True):
    """Only invoked at the first decision tick. Original state is unmodified
    until the simulated supervisor returns. No later samples enter the forecast.
    """
    if t-c.cycle_start!=20 or c.lifting:
        raise ValueError("not at the command boundary")
    proposal=copy(c)
    proposal.step(t)
    request=proposal.lifting
    veto=bool(enabled and hazard and request)
    if veto:
        # Same queue advancement and rejection duration as a stock refusal.
        c.rejected+=1
        c.cycle_start=t-119
        c.load_t,c.speed,c.lifting=0.,0.,False
    else:
        c.__dict__.update(vars(proposal))
    return request,veto
