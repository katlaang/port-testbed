# Four-sensor crane simulation

20 December 2026. The experiment did not establish consistent superiority over the strongest deterministic rule. The original model failed the false-alert ceiling. The follow-up stayed within budget and improved aggregate counts under separate calibration, but the improvement was sensitive to the cutoff and the type of sensor error.

## What was simulated

The original port crane has constant current during weighing. It has no useful pre-lift acceleration or resistance signal. This experiment adds a hypothetical instrumented platform and four synthetic observations, load, platform motor current, platform acceleration and resistance force. The model in protocol.md generates an independent noisy load cell and a second estimate based on current, acceleration and resistance together. No actual crane is operated or measured. All estimates precede the simulated command, with the same idealized veto as earlier experiments. The eight methods share the same data and schedules. The adaptive learned filter estimates seven sensor-error states from labelled training sequences. The analytical filter knows the development transition law and uses first-order measurement error propagation. The prior parallel review channel is unchanged.

## Original runs

In report.json the adaptive method left 9,587 and 9,622 unsafe motions. Under shared disturbances up to 78 and 76 normal episodes per 300 were flagged. The limit is two. The weighted rule passed across all conditions. Counts from methods failing the budget cannot establish superiority.

## Follow-up with variable offset magnitudes

See robust/followup.md, robust/report.json and robust/sensitivity.json. Both cohorts use the same fitted model and thresholds. Each condition has 1,200 incident scenarios and 1,200 matched healthy controls in four blocks. The entries below are remaining unsafe motions. Lower counts are better.

| Condition | AI, first | Best rule, first | AI, repeat | Best rule, repeat |
|---|---:|---:|---:|---:|
| Gradual changes | 3,674 | 3,687 | 3,795 | 3,813 |
| Switching offsets | 3,248 | 3,269 | 3,291 | 3,315 |
| Shared disturbance | 4,394 | 4,344 | 4,489 | 4,453 |

The best single rule overall was Bayesian filtering. It led the rules on the first two conditions. Inverse-variance weighting won under shared disturbances. All methods met the budget. AI and the Bayesian rule produced identical combined counts per block (0, 2, 1, 0 in cohort one and 1, 1, 0, 0 in cohort two). Neither guard caused false holds in those cohorts. The remaining alerts came from the existing review channel.

Overall AI left 11,316 versus 11,365 unsafe motions in the first cohort and 11,575 versus 11,636 in the second against the Bayesian rule. Paired descriptive 95% bootstrap intervals for the differences of 49 and 61 were [36, 63] and [46, 77]. These intervals are conditional on calibration. The models left most of the unguarded 14,928 and 15,336 unsafe motions unresolved. The adaptive AI is unsuitable for operational reliance.

At the common Bayesian threshold the learned filter left 11,378 versus 11,365 motions and 11,657 versus 11,636. At the common AI threshold it left 11,316 versus 11,308 and 11,575 versus 11,580. These comparisons weaken any attribution to learning. No threshold was changed in the main analysis.

## Reproduction

The root is the original experiment. The robust directory is a separate follow-up informed by the original failure. In either directory start with the Python sources and use Python 3.12, NumPy 2.3.5, scikit-learn 1.8.0 and cryptography 50.0.0. Set OPENBLAS_NUM_THREADS and OMP_NUM_THREADS to 1. In a fresh scratch copy run

    python reviews.py
    python model.py
    python trial.py
    python audit.py > report.json
    python -m unittest verify
    python verify.py > sensitivity.json

If the raw arrays and review logs are present, run only the last three commands. Use a new directory for generation. The logs are exclusive-create. Each scenario file contains both blocks of 1,200, with fresh measurement draws per prefix. Only the first half in prefix 0 and the second half in prefix 1 are scored. The tests check both halves. An initial verification test indexed the wrong half of the prefix 1 arrays. The test and common-cutoff diagnostic were corrected to match the planned analysis. No primary predictions or scores were changed. Five tests passed per version, including causal prefix checks, replay against stored results and comparison with the original tick-level crane model on a subset.
