# Can learned adaptation outperform an adaptive analytical filter?

20 December 2026 | Exploratory simulation | Port crane pre-lift study

**Conclusion.** The initial comparison favored the learned model by 11 unsafe motions at matched false-alert counts. That advantage disappeared with a common score cutoff. The replication exceeded the false-alert limit. A reproducible advantage over the strongest rule has not been demonstrated. Using recent sensor history helped both approaches in this simulation.

## Primary evidence

Counts represent unsafe crane motions remaining. Lower is better. Each run has four blocks of 300 configurations, paired healthy and incident arms, and three changes in error behavior. The same configurations recur across error families. Each control with a review or false hold counts once per family. The limit is two such controls in every block of 300.

| Run and condition | Static learned | Adaptive analytical | Adaptive learned | Combined false counts by block, both adaptive methods |
|---|---:|---:|---:|---|
| Initial, channel and sign switches | 1,830 | 1,688 | 1,683 | 1, 0, 2, 1 |
| Initial, ramp and reversal | 1,909 | 1,793 | 1,789 | 1, 0, 1, 1 |
| Initial, shared and local bias | 2,058 | 2,005 | 2,003 | 1, 0, 1, 1 |
| Initial total | 5,797 | 5,486 | 5,475 | Pass |
| Repeat, channel and sign switches | 1,765 | 1,631 | 1,631 | 0, 3, 1, 0 |
| Repeat, ramp and reversal | 1,830 | 1,700 | 1,696 | 0, 2, 0, 0 |
| Repeat, shared and local bias | 1,916 | 1,883 | 1,881 | 0, 2, 0, 0 |
| Repeat total | 5,511 | 5,214 | 5,208 | Fail |

Sources are report.json and repeat/report.json, fields remaining and blocks. The primary first-run comparison is 5,486 − 5,475 = 11 (0.20% of 5,486). Its paired bootstrap 95% interval is 3 to 19 fewer motions. Against frozen AI the difference is 322 (5.55%), interval 258 to 386. The analytical method also improved by 303 compared with the static pooled analytical model (5,789 − 5,486). The replication's descriptive differences are 6 and 303. No method was eligible across all repeat conditions. A null best_rule in the replication records this failure. The bootstrap conditions on the fitted models and calibration and omits their uncertainty.

## Sensitivity and measurement audit

The two filters express scores as log likelihood ratios. Separate calibration yielded cutoffs of 9.04158 for the analytical filter and 9.01412 for the learned filter. The following secondary analysis applies each cutoff to both. It was added after evaluating the replication and did not replace the primary analysis.

| Shared cutoff | Initial analytical | Initial learned | Repeat analytical | Repeat learned |
|---|---:|---:|---:|---:|
| Analytical | 5,486 | 5,486 | 5,214 | 5,226 |
| Learned | 5,474 | 5,475 | 5,202 | 5,208 |

Sources are sensitivity.json and repeat/sensitivity.json, summed over the three conditions. With either cutoff, in repeat block 78621 under switching errors, two existing reviews and one additional false hold occurred in three distinct normal episodes. The same limit would have failed at either cutoff. A smaller episode total in another block cannot offset that violation.

## Design and scope

Read protocol.md and repeat/replication.md. The model uses a posterior distribution over eight sensor error states and updates it after each load. The analytical filter uses the exact development parameters. The learned filter estimates parameters from annotated simulated sequences. Both receive the same three sensor averages, prior readings of that crane and configured noise scale. The static comparators reset their prior every time. None sees evaluation family labels or timing. The error families in challenge.py were held out of fitting and calibration. The shared and local case recombines known mechanisms. The synthetic load classes and base plant are familiar. Findings do not establish real equipment safety, continuous-weight performance, independent third-party validation or detection of an attacker. Motion prevention assumes a trusted instantaneous simulated veto and a separate parallel review stream.

All results use the previous in-memory port process and review channel. The root and repeat directories contain their own Python sources. Model parameters and thresholds in model.npz are identical in both. Switch, ramp and shared JSONL files contain paired scores by configuration. NPZ files contain synthetic inputs and decisions. METHODS in adaptive.py gives the column order. The review channel was rerun with its earlier development and calibration inputs. The previous regime-specific analytic comparator is represented by fixed specialists plus static and adaptive mixture rules. Giving any policy the test distribution in advance would violate the comparison.

## Reproduction

Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0, scikit-learn 1.8.0 and cryptography 50.0.0. Run in each directory with assertions enabled.

    python -m unittest discover
    python audit.py > check.json
    cmp report.json check.json
    python sensitivity.py > check-sensitivity.json
    cmp sensitivity.json check-sensitivity.json

For a fresh run copy that directory's Python files to an empty folder. Set OPENBLAS_NUM_THREADS and OMP_NUM_THREADS to 1. Run python adaptive.py, python reviews.py, python trial.py and python audit.py > report.json in order. Seven tests passed in each run, including prefix invariance, equal-parameter equivalence, all stored decisions and comparison with the one-second process model on a subset. Initial design and replication checksums are in freeze.sha256. SHA256SUMS covers all delivered files.
