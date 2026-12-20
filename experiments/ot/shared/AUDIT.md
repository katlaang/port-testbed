# Retrospective checks of earlier comparisons

## Did the recovery advantage survive equal numbers of restarts?

Source: recovery_audit.py, recovery.json and the three recovery CSV curves. On the 78205 cohort, 165 incident cases cleared the same eligibility gate. The two original policies used different physical quantities: predicted thermal exposure and planned outage duration. A common numeric cutoff on those quantities would have different meanings. Compare identical counts of lowest-risk choices instead, using original record order for ties. This is a retrospective ranking check, not a deployable online policy. Equal counts do not equalize total downtime or cargo risk.

| Restart choices | Verified thermal / duration | Spoiled units thermal / duration | Offline seconds thermal / duration |
|---|---:|---:|---:|
| Original 124 / 110 | 80 / 71 | 0 / 0 | 38,030 / 30,822 |
| 110 each | 72 / 71 | 0 / 0 | 31,263 / 30,822 |
| 124 each | 80 / 80 | 0 / 22 | 38,030 / 37,808 |

At 110 each, six wins and five losses give a net one, with a configuration-paired 95% interval of about −5 to +7. At 124 each there were three wins and three losses. The original nine additional verifications remain a valid policy comparison but do not establish a superior ranking. At the thermal policy's action counts in earlier cohorts, thermal versus duration verified 91 versus 92 and 90 versus 89, with spoiled units 0 versus 0 and 0 versus 42. No consistent verified-count gain is evident.

## Does a later matched-cutoff tie invalidate the earlier 26.7%?

The 26.7% was (2,246 − 1,647) / 2,246 in fusion/repeat under single-channel drift. The 5,486 versus 5,486 tie in adaptive/sensitivity.json used a different sample, model and comparator. It does not identify the cause of the earlier gap. The earlier effect describes a particular operating point against averaging by noise level, not superiority over the best analytical rule.

drift_audit.py regenerates the original three-sensor replication from its frozen model, seed and review logs. It checks the original counts and replays thresholds offset within each native score scale. In drift_curve.csv, −1 denotes published cutoffs. Other rows place the threshold at descending normal-episode maximum margins. Zero represents the most permissive observed boundary with zero extra false-hold episodes under strict comparison. At that point the learned model left 1,505 unsafe motions versus 2,084 for stratified averaging and 1,426 for the analytical rule. Each had three total normal reviews and no extra false holds. The learned model still beat averaging but lost to the analytical comparator. These are retrospective boundaries determined using evaluation controls. No new validation or unique causal explanation is claimed.

Run python recovery_audit.py and python drift_audit.py from this directory. The paired inputs are the adjacent archived verification witnesses and fusion/repeat records. The original containment gap and drift AUROC remain simulation measurements. They do not by themselves demonstrate external generalization or comparative superiority.
