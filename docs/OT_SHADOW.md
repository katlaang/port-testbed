# Controller-logic detection and restart triage

Exploratory simulator development, 20 December 2026. This is separate from the frozen Stage 6 records and the proposed Stage 7 campaign. No controller commands are sent. The benchmark does not measure containment, controller recovery or real-world safety.

## Reproduce

Base [port-testbed 090a53c](https://github.com/katlaang/port-testbed/tree/090a53c97270a6fe6edae4aa388e927bfc6f1e0f). Apply the included patch with `git am ot-shadow.patch` on a branch from that revision. The archive also includes the minimum runnable source in standalone/. Run there or from the patched repository root. Tested on Python 3.12.16 with numpy 2.3.5, scikit-learn 1.8.0 and cryptography 50.0.0. These differ from historical campaign pins. Use an isolated environment.

```sh
python -m unittest test_ot_shadow
python run_ot_shadow.py --seed 78203 --trace first.jsonl
python run_ot_shadow.py --seed 78204 --trace second.jsonl
```

Each JSON summary contains per-family counts. The trace option creates a new file, with one row per arm. Feature order is maximum level with pump off, number of pump-off samples above 11 m, maximum level with inlet open, maximum moving load, maximum moving current and count of moving loads above rating. Cargo inputs are scheduled restart duration, ambient temperature and coldest manifest temperature. Family is recorded only for evaluation. Scores are forest outputs, not calibrated probabilities.

## Observation study

Each seed generates 300 configurations from plan_v4. Each has three matched arms with identical starting conditions and noise draws, one normal, one tank controller incident and one crane controller incident. These are 300 clusters per cohort. The in-memory model uses process_v4 with one-second steps and Gaussian measurement noise. It omits network transport, persistence, configuration attacks and maintenance execution. This benchmark compares the relevant tank and crane checks from rules_v4 under nominal settings, not the full Stage 6 stack. The two-poll comparator uses the last 60 seconds' endpoints. The window uses 61 observations five seconds apart. A random forest trained on 360 separate configurations (78201) must exceed the maximum score on 200 calibration controls (78202). No model-only finding is eligible for recovery.

| Seed | Two polls | Window | Window plus review | Extra normal reviews |
|---|---:|---:|---:|---:|
| 78203 | 222 + 20 = 242 | 224 + 109 = 333 | 234 + 111 = 345 | 2/300 |
| 78204 | 232 + 33 = 265 | 232 + 117 = 349 | 243 + 120 = 363 | 2/300 |

Entries sum tank and crane detections out of 600. Both rule comparators flagged zero controls. The model adds reviews at a higher false-alert rate. Overloaded lifts can already have occurred before a reading, so detection does not imply prevention.

## Restart comparison

Only window-rule findings without planned changes enter the signed simulated intake and approval gate. For each eligible case we compare a fixed restart request, duration under 470 seconds (first spoiling duration in training), a classifier score below 0.1 and an exposure regressor. The latter predicts maximum cumulative seconds outside the manifest band plus the 199th ordered residual among 200 calibration cases (180.17 seconds). It retains estimates at or below 900 seconds. The margin is empirical. No guarantee applies under distribution shift.

| Seed | Fixed | Duration | Classifier | Exposure |
|---|---:|---:|---:|---:|
| 78203 | 166 (21) | 130 (0) | 130 (0) | 135 (0) |
| 78204 | 175 (24) | 130 (0) | 134 (0) | 139 (0) |

Cells show requests retained and, in parentheses, how many would spoil cargo. The process.Reefer model starts at manifest temperature and simulates 3,000 seconds including the outage. One unit per temperature group represents all identical units. Exposure triage also withheld 10 and 12 nonspoiling requests respectively (166 − 21 − 135 and 175 − 24 − 139). Consequences of delay remain unmeasured. The same physical model supplies training and evaluation outcomes. The exposure model was introduced after inspecting the first cohort. Both cohorts are exploratory. No claim of superiority or verified defense follows.

Before deployment evaluation, compare at a fixed review budget, capture time to first warning, and independently measure containment, recurrence, flow loss, missed maintenance, cargo and safety outcomes under matched actions.
