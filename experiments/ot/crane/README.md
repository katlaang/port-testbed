# Predicting unsafe crane lifts in the port simulator

20 December 2026. Offline exploratory study. No live controls, field deployment or formal safety validation.

## What worked

| Final cohort | Unprotected unsafe motions | Matched motions prevented | First unsafe lift prevented | Controls with any false alert | Safe loads held in controls |
|---|---:|---:|---:|---:|---:|
| Standard 78215 | 1,305 | 1,305 | 293/293 | 0/300 | 0 |
| Near limit 78212 | 1,324 | 1,323 | 292/292 | 1/300 | 0 |

Source files are final-results.json and final-*.jsonl, policy ridge. Each cohort has 300 incident and 300 healthy scenarios. The denominator for first-lift prevention excludes scenarios with no unsafe lift in the unprotected arm. The alert budget counts distinct normal scenarios with a review or hold, up to 2/300 in each cohort. The observed rates do not bound future rates. Safe throughput in healthy runs matched the healthy reference at 20,911 and 20,891 lifts respectively. The missed 41.5 tonne lift occurred in DEV-020, crane STS1, zero-based queue position 31 at simulated second 3641. Its forecast did not cross the 41.1 tonne decision threshold.

A forecast made from 19 one-second readings estimates the load two seconds before the decision. The guard raises an alarm only when a lift request conflicts with that forecast. The staged request arrives on the same simulated tick as the motion decision. There is no demonstrated two-second advance warning of a malicious command. Sending every forecast as an alert would flag 294/300 standard and 296/300 near-limit healthy runs. Many heavy loads are already rejected correctly. The separate simulated veto is essential.

## What the comparison establishes

The mean-load comparator with the same 0.1 tonne margin matched all final outcome counts. A plain mean at 41 tonnes prevented all 1,324 near-limit unsafe motions while holding one safe load in normal operation, producing 2/300 combined false episodes. It also held one safe load in incident runs. The learned estimator has no demonstrated advantage over averaging in these trials.

The separate review model initially flagged 300/300 normal near-limit runs. Adding near-limit training and calibration examples reduced this to 1/300 on seed 78212. Sensitivity is limited. The revised review channel on its own flagged only 24/300 crane incidents on that seed and 103/300 on 78215. It is distinct from the pre-motion guard. See review.json.

## Failure conditions

The original four-reading forest failed near the limit (27 unsafe motions remaining, 110/300 normal runs with holds, seed 78208). Increasing sampling helped with independent errors. When half the error variance persisted across samples for the same load (78210), the 19-reading model left 91 unsafe motions and caused false holds in 121/300 normal runs. The earlier review channel also flagged every normal run in that test. Later review recalibration cannot fix these holds. The guard is unsuitable for reliance on a single biased measurement stream. Independently measured load and realistic timing are priorities for further simulated verification.

Read reproduce.md for methods, source provenance, trace fields and commands. The three design records identify which changes followed inspection of earlier results. Scores are descriptive and are not a preregistered estimate. Do not treat simulated vetoes as operational safety controls.
