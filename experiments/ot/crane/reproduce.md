# Reproduction and interpretation

Run from the extracted directory using Python 3.12.16, NumPy 2.3.5, scikit-learn 1.8.0 and cryptography 50.0.0. Do not disable assertions. No equipment connection is used.

    python -m unittest test_prelift
    python score.py > check-a.json
    python dense_score.py > check-b.json
    python final_score.py > check-c.json
    cmp check-a.json results.json
    cmp check-b.json dense-results.json
    cmp check-c.json final-results.json

For full regeneration, use only the Python files in a separate empty directory. Each simulation writes new files exclusively. In a POSIX shell run

    for n in 78205 78206; do python generate.py "$n"; done
    for n in 78206 78205 78208; do python experiment.py "$n"; done
    python score.py > results.json
    for n in 78209 78210; do python controls.py "$n"; done
    for n in 78206 78209 78210; do python dense_run.py "$n"; done
    python dense_score.py > dense-results.json
    python review.py > review.json
    for n in 78212 78215; do python final_run.py "$n"; done
    python final_score.py > final-results.json

The original seeds, changes and later evaluations are described in design.md, followup.md and final-plan.md. The standard simulator comes from port-testbed 090a53c and the previous shadow implementation 49273e3. The new pre-motion boundary is specific to this offline experiment. The classifier trains on synthetic noisy weights and predicts whether a lift would be overweight. The later regression predicts load from a longer history with a fixed margin. Both assume known cycle timing, stable load, complete readings and a trustworthy independent ability to suppress a request. The simulated veto immediately advances the queue as a normal rejection would. No brake dynamics, reaction delays, mechanical faults, sensor validation or real control electronics are modeled. A simulated hold neither removes the controller fault nor proves safe field operation.

Each events, dense or final JSONL row contains a matched configuration with two cranes per arm. Each event array contains queue index, simulated decision second, evaluation weight, forecast, request, hold, motion. For the later runs the forecast column contains a binary threshold decision. Ground truth is used by the simulator and scorer, never directly as a forecast input. Match by configuration, crane position and queue index, not timestamps. Rejecting a lift changes the schedule and can expose extra loads. A blocked load counts toward matched prevention only if that same item moved unsafely without protection. The remaining count includes all unsafe motions in the guarded run. Separate counters record safe loads incorrectly held during incidents. No guard applies to the healthy reference. False episodes count a control once even when both channels flag it.

The earlier review detector is evaluated separately on the original observation schedule. Its alerts are combined by episode ID with guard alerts for the normal controls. It has no direct path to actuation. The first near-limit stress cohort measures guard-only false holds. Later cohorts measure both channels. The correlated-error test uses independent noise for the older observer and a persistent per-load component for the new guard. The later review recalibration does not change the guard. A result for independent noise cannot establish resilience to correlated error. Review counts on incidents refer to a separate simulation without prevention and do not measure incident identification after intervention.
