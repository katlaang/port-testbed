# Shared sensor error and paired audit

20 December 2026. Exploratory simulator results. **Consistent superiority was not established.** Two approaches are retained, including the negative results. Each cohort has 1,200 paired configurations in four blocks. Configurations recur across error families. Every healthy episode with an existing review or erroneous hold counts once per family. Maximum two per 300, in every block. No alerts were suppressed.

## Follow-up comparing overload probabilities

The adaptive filter estimates transition frequencies between 15 shared and local disturbance states from labelled synthetic sequences. All likelihood filters use the same four pre-motion channels, physical conversion, 7% overload prior and 0.999 posterior decision cutoff. The posterior is a model estimate and has no demonstrated calibration guarantee. The older weighted comparator uses its own original units and is an additional hurdle. It is excluded from any claim about identical probability cutoffs. The previous review channel was recalibrated on new development controls for all methods. Details are in probability/protocol.md.

Unsafe motions remaining, smaller is better. Source is probability/report.json, main, remaining. The strongest deterministic rule per condition was selected among eligible rules, without counting either learned method.

| Error pattern | First AI | First best rule | Repeat AI | Repeat best rule | Best rule |
|---|---:|---:|---:|---:|---|
| Alternating shared and local | 2,390 | 2,402 | 2,342 | 2,370 | Sticky |
| Persistent shared offset | 2,481 | 2,422 | 2,405 | 2,359 | Diffusion |
| Smooth reversal | 2,332 | 2,337 | 2,248 | 2,275 | Diffusion |

Sticky retains 90% of the last state distribution and mixes in 10% prior. Diffusion favors nearby offsets. The best single deterministic method across patterns was diffusion in both cohorts. The AI left 7,203 versus 7,167 unsafe motions in the first and 6,995 versus 7,006 in the repeat. Rule minus AI was −36 (paired descriptive 95% interval −68 to −4) and +11 (−22 to +44). Performance varied across error conditions. Both passed the budget in all blocks. The AI guard added zero false holds. Its combined counts were [0, 0, 1, 0] per condition in the first and [2, 0, 1, 1] in the repeat. The diffusion comparator had one extra false hold under alternating errors in the repeat. Against the best rule for persistent bias the counts were identical. The intervals do not capture uncertainty from fitting or model selection in earlier experiments.

## Original matched normalized threshold

The root experiment compared explicit estimates of common measurement bias in tonnes. The previous weighted baseline and all corrections used the exact same normalized cutoff, 5.358940217747161. With a 0.1 tonne noise scale this means a corrected estimate above 41.535894 tonnes, higher than the simulated 41.5 tonne overweight class. Removing measurement bias can remove the signal that crosses the threshold. The first cohort left 14,183 unsafe motions for adaptive correction versus 13,452 for uncorrected weighting. The repeat left 13,956 versus 13,216 and failed the budget because the existing review channel alone produced three reviews in one block. See report.json for the common ±5% analysis. The original freeze is recorded in initial.sha256. A simulator shape error interrupted generation. We explicitly broadcast the shared disturbance to both channels, preserved the fitted model, recorded freeze.sha256 and reran before scoring.

These synthetic trials assume a hypothetical weighing platform and an ideal pre-motion veto. Performance cannot establish field safety or controller containment. The original simulations have two load classes and no actual sensor hardware. Neither comparison justifies deploying this guard.

## Reproduction

From this directory, use Python 3.12, NumPy 2.3.5, scikit-learn 1.8.0, SciPy 1.17.0 and joblib. Keep the parent repository layout. Set OPENBLAS_NUM_THREADS and OMP_NUM_THREADS to 1. In both directories the committed gzip episode logs support python audit.py without raw arrays. Compare its output with report.json. For full regeneration use a clean checkout, run python reviews.py, then python fit.py in the root experiment only, then python trial.py and python -m unittest test_shared in each directory. Only load your locally generated joblib file. The probability run fits its state model in memory. Large generated readings and locally generated fitted objects are omitted. freeze.sha256 includes hashes for regeneration. The tests verify temporal causality, decision comparisons, stored results, individual episodes, and tick-level crane behavior on a subset.

See [the paired audit](AUDIT.md) for the previous recovery and drift claims.
