# Crane sensor fusion under persistent measurement errors

20 December 2026 | Exploratory port simulator evaluation

**Finding.** Learned fusion outperformed the three-sensor mean calibrated by noise level in all three replication conditions. Its largest gain was under single-channel drift. It did not consistently beat the analytic rule informed of the exact simulated error distribution. No physical equipment was involved.

## Replication results

Each row uses the same 1,200 incident configurations and 1,200 normal controls, partitioned into four blocks of 300. Counts are unsafe motions remaining over the simulation horizon. Smaller is better. The three methods shown had identical observed counts of normal episodes with any alert in each block. Each stayed below or at two per block.

| Persistent error | No guard | Mean by noise level | Analytic rule | Learned fusion | Normal episodes flagged by each, in block order |
|---|---:|---:|---:|---:|---|
| Independent offsets | 5,134 | 1,200 | 945 | 1,016 | 0, 1, 1, 1 |
| One channel shifts on half the loads | 5,134 | 2,246 | 1,657 | 1,647 | 0, 1, 1, 1 |
| Shared offset | 5,134 | 2,314 | 2,213 | 2,213 | 0, 2, 1, 1 |

Source is repeat/report.json. Against the mean calibrated separately by noise level, the AI reduced unsafe motions by 184, 599 and 101 respectively. The paired descriptive 95% intervals were [149, 220], [544, 656] and [77, 125]. Under drift the reduction is 599 / 2,246 = 26.7%. Against the analytic comparator the differences were −71 [−96, −47], 10 [−4, 24] and 0 [−9, 9]. Positive values favor AI. The intervals resample paired configurations within blocks, conditional on the fitted models and thresholds. They omit calibration uncertainty and multiple-comparison adjustment.

Under drift, the AI blocked 3,509 matched unsafe items, while schedule changes exposed 22 additional unsafe motions, leaving 5,134 − 3,509 + 22 = 1,647. It prevented the first unsafe lift in 792 of 1,171 affected episodes. No safe load was held under drift in the replication. Shared bias caused one false hold. This level of residual harm precludes a claim of operational safety.

## Integrity assessment

Source is repeat/integrity.json and repeat/drift.npz. The first 25 loads per crane form 60,000 observations. At the diagnostic threshold of 0.5, 26,325 of 30,122 extra shifts were flagged (87.4%), with 578 false flags among 29,878 unshifted loads (1.93%). In 25,656 shifted loads, the flag and top-ranked sensor were both correct (85.2%). Drift AUROC was 0.988. These internal scores identify an additional single-channel shift, not ordinary offsets or shared bias. They are not routed to operators. Publishing them as alerts would change the budget. The combined alert count includes existing operator reviews and erroneous holds.

## First run and changes

The root report.json preserves the original experiment. With drift, AI had four false episodes in the first block and failed the limit. The analytic rule had three and failed too. Under independent errors AI left 742 unsafe motions versus 651 for the analytic rule. Under shared bias the corresponding counts were 1,910 and 1,928. The small shared-bias advantage did not repeat. See design.md and repeat/repeat.md. We increased calibration from 6,000 to 30,000 simulated queues per error regime and used the 99.95th instead of the 99.8th percentile across all methods, then evaluated new configurations and new sensor errors. The stricter calibration trades sensitivity for fewer false stops. The replication was designed after seeing the initial results. Neither run was externally preregistered.

## Assumptions and boundaries

The three sensors are hypothetical. Measurements model a stationary 40.5 or 41.5 tonne load and known noise category, a restrictive two-class setting. The learned mixture uses supervised synthetic training with labelled shifts. The analytic rule knows the noise and fault distributions. All policies receive regime-specific calibration, so the experiment does not establish adaptation to unknown changes. Prior reviews run on a parallel healthy observation stream. The guard uses sufficient statistics for 19 independent readings conditional on each load's persistent offset. It assumes the same synchronous simulated veto used in the prior crane study. It does not clear compromised logic, establish trusted sensor provenance, or verify hardware timing. The same scenarios recur across error conditions, so do not sum them as independent observations.

## Audit and reproduction

The original process and prior review modules derive from port-testbed 090a53c and earlier OT shadow and crane experiments. No external data were used. Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0, scikit-learn 1.8.0 and cryptography 50.0.0 were used. In each directory run these commands with assertions enabled.

    python -m unittest discover
    python audit.py > rescored.json
    cmp report.json rescored.json

For a full rerun copy that directory's Python files alone to an empty folder, set OPENBLAS_NUM_THREADS and OMP_NUM_THREADS to 1, and execute

    python reviews.py
    python freeze.py
    python run.py > integrity.json
    python audit.py > report.json

Each run includes 13 tests. The tests recompute forecasts from the stored readings and compare the accelerated event replay with the original tick model for one configuration per block under each method, condition and controller state. The audit rejects mismatched order, incomplete pair counts and unexplained differences in unsafe motions. A timing adjustment records when an early false stop brings an item forward to a healthy rejection before second 600. This occurred once for the initial stratified comparator and is not credited as a guard prevention.

The per-regime JSONL files contain policy-level results per configuration. NPZ arrays store matched loads, measurements, simulated shift components, scores and guard decisions. Readings are ordered by configuration, crane and queue index. For drift, components 1 to 3 indicate positive shifts and 4 to 6 negative shifts. Component zero has no extra shift. Channel indices start at zero. Decision columns follow METHODS in fusion.py. The report's false field counts false holds, combined counts normal episodes with any alert, and bad_holds counts safe items blocked during incident scenarios. Internal integrity flags are recorded separately. The SHA256SUMS file covers the distributed files.
