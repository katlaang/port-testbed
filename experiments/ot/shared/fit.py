import start
import joblib
import numpy as np
from shared_model import train
if __name__=='__main__':
    models=train()
    joblib.dump(models,'trained.joblib',compress=3)
    print(np.load(start.BASE/'frozen.npz')['cut'][2])
