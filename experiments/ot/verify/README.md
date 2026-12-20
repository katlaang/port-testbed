# Controller recovery under matched alert budgets

20 December 2026 | PREDICT-SHIELD port simulator | Exploratory follow-up

The thermal model retained more recoveries than a duration cutoff without simulated cargo spoilage. Availability was within the specified limits on every selected restart, at a higher total cost than the duration cutoff. A fixed policy achieved more complete successes while also spoiling cargo. These findings concern response selection in a deterministic simulation.

## Separate replication, seed 78205

300 configurations each provided one normal control and two controller incidents. All policies received the identical 339 incident alerts and two false reviews per 300 normal cases (0.67%). Only the 328 window-rule incident alerts could lead to an action. The 11 additional model-only incident alerts and both normal alerts remained advisory. Scheduled changes excluded 163 of the 328. There were no false interventions. All 600 incidents count in the comparison.

| Policy | Contained | Fully verified | Spoiled units | Total offline seconds | Combined shortfall, m³ |
|---|---:|---:|---:|---:|---:|
| Monitor | 0 | 0 | 0 | 0 | 35,296 |
| Restart all eligible | 165 | 89 | 319 | 60,475 | 120,286 |
| Duration under 470 s | 110 | 71 | 0 | 30,822 | 76,785 |
| Cargo classifier | 125 | 81 | 0 | 38,776 | 88,237 |
| Thermal regressor | 124 | 80 | 0 | 38,030 | 87,015 |

Totals span all incident arms. See report.json, third entry. The thermal policy gained 10 verified cases and lost one against duration, a net 9/600 or 1.5 percentage points. The exploratory paired 95% percentile interval was 0.50 to 2.67 points. It used 7,208 more controller-offline seconds and 10,229 m³ more shortfall in total (differences computed before rounding). The classifier had one additional verified case. No correction for multiple comparisons or field generalization is implied.

All 80 selected tank incidents passed the full criteria. Each of the 44 selected crane incidents had a prior overweight lift. No new breach occurred in any of the 124 selected runs. The maximum outage was 542 s and maximum shortfall 944.81 m³. Total missing crane lifts relative to clean simulations, summing positive deficits, were 526. Lift deficits are reported outside the two availability thresholds. Among the other 476 incidents, DEV-109 PLC exceeded the flow limit while deferred for scheduled maintenance. These were incomplete responses, not successful interventions.

## Earlier cohorts, retrospective

| Seed | Normal reviews | Thermal contained | Thermal verified | Duration verified | Difference in percentage points, 95% interval |
|---|---:|---:|---:|---:|---|
| 78203 | 2/300 | 135 | 91 | 89 | 0.33 [−0.33, 1.00] |
| 78204 | 2/300 | 139 | 90 | 86 | 0.67 [0.17, 1.33] |

The two reconstructed prediction summaries matched the earlier outputs byte for byte. These samples informed development. Keep them separate from 78205.

## What was checked

See design.md. The replay advances the original tank and crane dynamics to the final sensor reading and simulates another 3,000 seconds. Intact isolation rejects repeated simulated disturbances by construction. Broken isolation accepts them. Program reload is modeled as clearing the simulator's logic flags. The witness counts recurrence and clean seconds. On copies of final states, probe.py checks high-level shutoff, pump operation and both crane overload interlocks. This supplementary check was added after first scoring. Replaying with it left all summary scores identical. On 78205 the 124 thermal selections faced 1,176 simulated challenges. Zero of those 124 remained contained in the broken-isolation counterfactual.

The scorer uses separate code and reads recorded state summaries, independent of model scores for outcome classification. It shares the simulation and author with the replay. No third-party audit, hardware attestation, network isolation test, real operator approval or field validation was performed. The model decides whether to retain a proposed restart. The simulator implements the recovery. All policies use the same signed fixture gate and window-rule action eligibility. This design cannot establish an AI detection advantage at equal false alerts. The next useful test is earlier crane warning before a lift begins.

## Reproduction

Source is based on port-testbed 090a53c and the local OT shadow work 49273e3. Use Python 3.12.16, numpy 2.3.5, scikit-learn 1.8.0 and cryptography 50.0.0. From this directory run the following commands.

    python verify.py > rescored.json
    cmp report.json rescored.json
    python -m unittest discover

For a fresh replay, copy the Python files alone into a new empty directory. For each of 78203, 78204 and 78205, run python generate.py SEED and then python replay.py SEED with the numeric seed substituted. Run python verify.py to score. Generation refuses to overwrite traces. The numeric JSONL files contain predictions. The witness files contain matched plant summaries, with broken and restart arms only where eligible. Unchanged decisions reuse deterministic outcomes. The two JSONL sets can be joined by seed, config and family. The scorer uses the original alternating planned-change schedule. design.sha256 records the initial design and prediction code. SHA256SUMS covers the delivered files.
