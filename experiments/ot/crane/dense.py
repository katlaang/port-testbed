"""Exploratory load forecasting with 19 one-second readings."""
import numpy as np
from sklearn.linear_model import Ridge
from prelift import commit


def train():
    rng=np.random.default_rng(78211)
    loads=rng.uniform(8,55,16000)
    X=loads[:,None]+rng.normal(size=(len(loads),19))*rng.choice([.1,.3,.6],(len(loads),1))
    return Ridge(alpha=1.).fit(X,loads)
