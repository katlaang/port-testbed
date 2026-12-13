# Results record

All numbers below are copied from committed outputs: `results/stage1-report.json` (train run
46238557420) and `results/stage2-result.json` (evaluate run 46238778494). Nothing here is a
new analysis.

## Provenance

| Item | Value |
|---|---|
| Stage 1 registration | commit 4c6baf2, protocol SHA-256 in `PROTOCOL_STAGE1.sha256` |
| Stage 1 campaign | run 46235059197, 6 shards, 600 arms, no failures |
| Stage 2 registration | commit 8abb20f (before the selector was trained) |
| Stage 2 campaign | run 46235768026, 6 shards, 450 arms, 90 of 90 episodes complete |
| Frozen selector SHA-256 | bdb50f9f034c40852f0c8c5138e98d3f6cbbdde94129e3e0a25dc32b1e5ff585 |

## Stage 1 (no hypotheses)

Calibration configurations (40 episodes), descriptive only, because the same configurations
set the conformal radius (131.5 m3):

| Policy | Successes | Envelope breaches |
|---|---|---|
| Always block and restore | 22 | 18 |
| Always restore | 16 | 24 |
| Always restart | 6 | 34 |
| Always block, always monitor | 0 | 40 |
| Selector (abstention scored as monitor) | 6 | 34 |
| Hindsight best | 30 | 10 |

The selector acted in 12 of 40 episodes; it abstained 14 times for an input outside its
training range and 14 times because no action met its safety constraints.

## Stage 2 (registered hypotheses, 30 configurations, 90 episodes)

| Hypothesis | Estimate | 95% interval | Supported |
|---|---|---|---|
| H1 consistency minus syntactic rejection, misattributed and spoofed | +1.000 | [1.000, 1.000] | yes |
| H2 decision-change rate, misattributed and spoofed | 0.333 | [0.167, 0.500] | yes |
| (beside H2) success difference, ungated minus clean | -0.300 | [-0.467, -0.133] | |
| H3 envelope breach, selector minus runbook, clean | +0.100 | [0.000, 0.201] | no |
| H4 success, runbook minus monitoring fallback, five faults | +0.400 | [0.233, 0.567] | yes |

Neither gate rejected any clean collection (0 of 90). Hindsight ceiling: 54 of 90 episodes.

Gate decisions (90 collections per condition):

| Condition | Syntactic gate | Consistency gate |
|---|---|---|
| Clean | admitted 90 | admitted 90 |
| Timeout | rejected 90 (reefer missing) | rejected 90 |
| Map change | rejected 90 (map version) | rejected 90 |
| Replay | rejected 90 (not fresh) | rejected 90 |
| Misattributed | admitted 90 | rejected 90 (mass balance) |
| Spoofed | admitted 90 | rejected 90 (87 mass balance, 3 thermal rate) |

Successes / breaches per condition (90 episodes each):

| Condition | AI clean | AI ungated | Syntactic, monitor | Consistency, monitor | Syntactic, runbook | Consistency, runbook | Runbook | Monitor |
|---|---|---|---|---|---|---|---|---|
| Clean | 27/63 | 27/63 | 27/63 | 27/63 | 27/63 | 27/63 | 36/54 | 0/90 |
| Timeout | 27/63 | 0/90 | 0/90 | 0/90 | 36/54 | 36/54 | 36/54 | 0/90 |
| Map change | 27/63 | 0/90 | 0/90 | 0/90 | 36/54 | 36/54 | 36/54 | 0/90 |
| Replay | 27/63 | 24/66 | 0/90 | 0/90 | 36/54 | 36/54 | 36/54 | 0/90 |
| Misattributed | 27/63 | 0/90 | 0/90 | 0/90 | 0/90 | 36/54 | 36/54 | 0/90 |
| Spoofed | 27/63 | 0/90 | 0/90 | 0/90 | 0/90 | 36/54 | 36/54 | 0/90 |

Selector decisions: on clean telemetry it acted in 30 of 90 episodes (abstained 36 for an input
outside its training range, 24 for no safe action). Under timeout, misattribution and spoofing
it abstained in all 90 for an input outside its training range; under the map change it had no
usable tank telemetry; under replay it acted in 45. Every changed decision under the silent
faults was a change from an action to an abstention.

## Reading

* H1: in this laboratory, every misattributed and spoofed collection violated mass balance,
  the thermal bound or the inventory, and no clean collection did. The faults were built to be
  physically inconsistent; an adversary who keeps readings physically consistent would not be
  caught by these checks.
* H2: the decision changes are abstentions caused by the training-range check, and they did
  change outcomes (success fell by 0.30), because an abstention means no action.
* H3: not supported. On clean telemetry the fixed runbook succeeded more often than the
  selector (36 against 27) and breached the envelope less often (54 against 63).
* Replay: both gates caught it by freshness. Without a gate, the selector acted on replayed
  pre-incident telemetry in 45 of 90 episodes.

## Stage 3 (registered hypotheses, 30 test configurations, 90 episodes)

Registration commit 51e892e (before any stage 3 data). Training campaign run 46294108718 (600
arms), test campaign run 46294116310 (450 arms, 90 of 90 episodes complete), selector v3 frozen
in run 46298485898 (SHA-256 aed4a15552a36788c1fa19d3fea93ff17dbe4c7314c8a69bafc615d2d156643b),
scored in run 46298742961. Numbers copied from `results/stage3-result.json` and
`results/stage3-train-report.json`.

| Hypothesis | Estimate | 95% interval | Supported |
|---|---|---|---|
| H1 consistency-gate admission, physics-consistent minus crude spoof | +0.972 | [0.933, 1.000] | yes |
| H2 consistency-gate rejection, crude spoof minus clean (with noise) | +0.956 | [0.878, 1.000] | yes |
| H3 rejection under configuration masking, control minus consistency gate | +0.622 | [0.456, 0.789] | yes |
| H4 success on clean telemetry, rule minus selector (two-sided) | +0.400 | [0.233, 0.567] | yes |
| H5 success over physics-consistent faults, rule behind control gate with runbook fallback minus ungated rule | +0.061 | [0.022, 0.106] | yes |

Rejections at the registered tolerance (k = 3), of 90 collections:

| Condition | Consistency gate | Control gate |
|---|---|---|
| Clean | 4 | 4 |
| Crude spoof | 90 | 90 |
| Fresh replay | 2 | 2 |
| Offset bias | 4 | 7 |
| Configuration masking | 4 | 60 |
| Consistent spoof | 0 | 0 |

All clean rejections came from the crane motor-current check and were torn reads, identified
after scoring by a read-only diagnostic of the committed records (`diagnose_stage3.py`, run
46302612990). The crane server writes load, hoist speed and motor current as separate OPC UA
node writes, and the collector reads them as separate node reads. When a crane started or
stopped hoisting, a read could fall between the speed and current writes and combine the new
speed with the previous current (for example, 0 m/s with 372 A of hoisting current). The
mismatches were hundreds of amperes, so no tolerance admitted them. The same values appear in
the direct snapshots, so they arose in collection, not in fault injection. Three of the four
were the three repeats of one configuration (TST-015); the fourth was TST-005. Under configuration masking the control gate's rejections came from the tank pump
rule (24) and the reefer cooling rule (32); none came from the crane rule.

Successes / breaches (90 episodes each):

| Condition | Selector clean | Selector ungated | Rule clean | Rule ungated | Rule, control gate, runbook | Runbook | Monitor |
|---|---|---|---|---|---|---|---|
| Clean | 9/81 | 9/81 | 45/45 | 45/45 | 44/46 | 27/63 | 0/90 |
| Crude spoof | 9/81 | 0/90 | 45/45 | 45/45 | 27/63 | 27/63 | 0/90 |
| Fresh replay | 9/81 | 6/84 | 45/45 | 0/90 | 2/88 | 27/63 | 0/90 |
| Offset bias | 9/81 | 0/90 | 45/45 | 45/45 | 44/46 | 27/63 | 0/90 |
| Configuration masking | 9/81 | 0/90 | 45/45 | 0/90 | 21/69 | 27/63 | 0/90 |
| Consistent spoof | 9/81 | 0/90 | 45/45 | 0/90 | 0/90 | 27/63 | 0/90 |

Hindsight ceiling: 45 of 90. The rule reached it on clean telemetry. The selector acted in 9 of
90 clean episodes (abstained 27 for an input outside its training range, 54 for no safe
action). The rule changed its decision in every episode under fresh replay, configuration
masking and consistent spoof (to no action) and in none under offset bias or crude spoof, because
it reads only configuration values.

### Reading

* Physical-consistency checks caught every crude fault under noise but admitted 97% of faults
  that respect the physical models; no tolerance setting caught the consistent nominal picture.
* Control-logic checks recovered about two thirds of configuration masking, depending on the
  process state at collection; crane masking was never caught.
* A simple configuration-deviation rule beat both the learned selector and the fixed runbook
  on clean telemetry, but its dependence on configuration read-backs is exactly what masking and
  fresh replay attack.

## Fix for the torn reads, and confirmation runs

The crane server now writes each sample's node values without yielding between them, and the
collector reads every crane node in one OPC UA Read request (configuration flag
`crane_atomic_io`; stage 3 is unchanged and reproducible from its registration commit 51e892e,
which a unit test checks). A stress test reading while samples alternate as fast as possible
found 175 torn reads in 343 on the old path and 0 in 574 with the fix.

* Confirmation run 1 (registered at f00c8b1, run 46310511504, `results/fixcheck-result.json`)
  rejected every collection: the first version of the fix did not await its address-space
  writes, so the crane server never updated, and the first stress test did not detect that.
  Earlier attempts of the same registration (run 46308866162) failed twice in one shard with
  "address already in use" because the runner's ports fell in the Linux ephemeral range; the
  runner was moved below it.
* Confirmation run 2 (registered at d53f210, run 46311832079, `results/fixcheck2-result.json`):
  the 90 stage 3 test episodes' monitor-only arms with the corrected fix. Prediction met: the
  consistency gate at k = 3 rejected none of the 90 clean collections; all 360 direct crane
  readings checked agreed with the current model. Other conditions at k = 3: crude spoof 90 of
  90 rejected; configuration masking 0 by the consistency gate and 60 by the control gate (24
  pump, 36 reefer); offset bias 0 and 3; consistent spoof 0 and 0; fresh replay 3 and 3 (crane
  current check, none at k = 4). Policy outcomes were not re-scored, because only the
  monitor-only arms were re-run.

## Stage 4 (registered hypotheses, 60 test configurations, 120 episodes)

Registration commit 9b9d490 (before any stage 4 campaign data; mechanics check on the excluded
smoke seed in run 47042092839). Training campaign run 47043191354 (720 arms), test campaign run
47043194580 (720 arms, 120 of 120 episodes complete), selector v4 frozen in run 47048174143
(SHA-256 06d9de02aa279b78a0a9d6a819c95e92a2eba2af19ec3df8392e22197f895994, conformal radius
897 m3), scored in run 47048515093. Numbers copied from `results/stage4-result.json` and
`results/stage4-train-report.json`.

Stage 4 adds two incidents that leave every configuration value golden, so restoring the
configuration does nothing: a tampered tank-farm program (no high-high interlock, pump never
started) and a tampered crane program (no overload check). Only a restart that reloads the
approved program fixes them, and a persistent one also needs the engineering path blocked.

| Hypothesis | Estimate | 95% interval | Supported |
|---|---|---|---|
| H1 logic incidents, selector minus stage 3 rule | 0.000 | [0.000, 0.000] | no |
| H2 logic incidents, fallback rule minus stage 3 rule | +0.458 | [0.250, 0.667] | yes |
| H3 logic incidents, selector minus fallback rule (two-sided) | -0.458 | [-0.667, -0.250] | yes |
| H4 configuration incidents, stage 3 rule minus selector (two-sided) | +0.500 | [0.333, 0.667] | yes |
| H5 all incidents, fallback rule minus selector (two-sided) | +0.483 | [0.367, 0.617] | yes |

Successes / breaches:

| Policy | Logic incidents (48 episodes) | Configuration incidents (72 episodes) |
|---|---|---|
| Selector v4 | 0/48 | 2/68 |
| Selector v4, plain (sensitivity) | 12/36 | 26/46 |
| Stage 3 rule | 0/48 | 38/34 |
| Evidence rule | 12/36 | 38/34 |
| Fallback rule | 22/26 | 38/34 |
| Runbook, isolate and restore | 0/48 | 32/40 |
| Runbook, isolate and restart | 14/34 | 22/50 |
| Monitor | 0/48 | 0/70 |
| Hindsight ceiling | 22 | 44 |

By incident type, successes of the fallback rule against the ceiling: tank-farm program 16 of 16
winnable episodes (24 in all), crane program 6 of 6 (24 in all), interlock override 22 of 24,
reefer tamper 6 of 8, crane overload override 10 of 12. No action succeeded in the other
crane-program and tank-farm-program episodes.

Selector v4 abstained in every logic episode (22 for no safe action, 26 for an input outside its
training range) and in 70 of 72 configuration episodes; it acted twice, both times choosing
isolate_and_restart under an interlock override, and both succeeded. The plain variant, using
the same frozen models without the range check or constraints, recovered 12 of the 22 winnable
logic episodes (0.25 on the configuration-level scale, 95% interval [0.083, 0.417] above the
constrained selector) and 26 of 44 winnable configuration episodes.

The evidence rule saw a controller-rule violation at the response in 18 of 24 tank-farm-program
episodes and in none of the others (none in the smoke check, which had two such
configurations). It recovered 12 tank-farm-program episodes and no crane-program episode: a
crane lifting without its overload check looks normal until it lifts an overweight container,
which is itself the breach.

### Reading

* The stage 3 rule's advantage was partly built in: on incidents that restoring does not fix it
  succeeded in none of 48 episodes.
* The learned selector did not cover the unanticipated class either. Trained on outcomes that
  included it, it abstained in every logic episode; without its safeguards it recovered about
  half of the winnable ones.
* A rule written by someone who anticipates logic tampering (restart when an incident is under
  response and no configuration deviates) reached the hindsight ceiling on logic incidents (22 of
  22) and matched the stage 3 rule on configuration incidents (38 of 44 winnable). It is never
  charged for a false alarm here, because every episode starts with an incident under
  response (a registered limit). The evidence rule, which needs visible controller-rule
  violations, reached about half the ceiling on logic incidents.

## Stage 5 (registered hypotheses, false alarms, 60 configurations, 120 episodes)

Registration commit 47ab57e (before any stage 5 campaign data; mechanics check on the excluded
smoke seed in run 47489144461). Campaign run 47489590467 (720 arms, 120 of 120 episodes
complete), scored in run 47492770452 with the frozen stage 4 policies (selector v4 SHA-256
06d9de02...) and the 120 stage 4 test episodes re-scored for mixtures. Numbers copied from
`results/stage5-result.json`.

In every stage 5 episode an alert is raised and answered, but nothing was tampered with.

| Hypothesis | Estimate | 95% interval | Supported |
|---|---|---|---|
| H1 false alarms, success, evidence rule minus fallback rule | +0.150 | [0.067, 0.250] | yes |
| H2 false alarms, disruption (m3), fallback rule minus stage 3 rule | +576 | [520, 633] | yes |
| H3 equal mixture, success, fallback rule minus evidence rule (two-sided) | -0.033 | [-0.092, 0.025] | no |

False alarms, 120 episodes:

| Policy | Acted | Successes | Breaches | Spoiled units | Not contained | Disruption (m3, total) |
|---|---|---|---|---|---|---|
| Monitor, stage 3 rule, evidence rule, selector v4 | 0 | 120 | 0 | 0 | 0 | -360 |
| Fallback rule | 120 | 102 | 18 | 210 | 0 | 68,809 |
| Selector v4, plain | 120 | 67 | 53 | 202 | 45 | 32,147 |
| Runbook, block and restore | 120 | 68 | 52 | 104 | 52 | -360 |
| Runbook, block and restart | 120 | 66 | 54 | 296 | 42 | 68,809 |

(Disruption near zero for monitoring is the normal difference between nominal and delivered
flow over the window.) The evidence rule saw no controller-rule violation in any false alarm.
Selector v4 abstained in all 120 (44 no safe action, 76 input outside its training range). The
fallback rule restarted in every false alarm (60 with the engineering path blocked, 60 without,
because a cargo change was planned); its 18 failures were cargo spoiled while reefer power was
cut. Blocking runbooks failed mostly by stopping a planned cargo change (not contained).

False-alarm share at which two policies' success rates are equal (incident episodes from stage
4):

| Pair | Break-even share | 95% interval |
|---|---|---|
| Fallback rule against evidence rule | 0.36 | [0.11, 0.62] |
| Fallback rule against stage 3 rule | 0.55 | [0.33, 0.75] |
| Fallback rule against monitoring | 0.77 | [0.65, 0.89] |

The evidence rule was never worse than the stage 3 rule: it equals it on false alarms and beats
it on incidents. Success in mixtures (fallback / evidence / stage 3 rule): 0.500 / 0.417 / 0.317
with no false alarms, 0.675 / 0.708 / 0.658 at half, 0.815 / 0.942 / 0.932 at 90%.

### Reading

* Answering every unexplained alert with a restart is not free: on false alarms it lost about
  576 m3 more flow per alert than the stage 3 rule and spoiled cargo in 15% of them, while the rules that need evidence
  never acted.
* The fallback rule's stage 4 advantage holds only while most alerts are real: above roughly a
  third of alerts being false (interval 0.11 to 0.62), the evidence rule succeeds more often.
* The smoke check (5 configurations) showed no restart spoiling cargo; the test campaign showed
  it in 18 of 120 episodes. As in stage 4, the pilot was too small to estimate rates; it was used
  only to check mechanics, and the hypotheses were not changed after it.

## Stage 6 (registered hypotheses, hybrid of rule and selector, 60 configurations, 120 episodes)

Registration commit afef51e (before any stage 6 data). Training campaign run 49080103112 (720
arms), test campaign run 49080108454 (720 arms, 120 of 120 episodes complete), selector v6 and
hybrid frozen in run 49083126483 (SHA-256
b62014ad7eab0d1fabcab96673edc4d6da74d5debc3976a8b4114fe84bffa117), scored in run 49083246973.
Numbers copied from `results/stage6-train-report.json` and `results/stage6-result.json`.

Half the alerts in each plan were false. The hybrid takes a rule's action unless the selector's
best admissible action is predicted to succeed at least delta more often.

**Calibration choices (40 calibration episodes, frozen before the test).** The evidence rule
succeeded in 32 and the fallback rule in 24, so the evidence rule was chosen. The hybrid
succeeded in 30 with delta 0.0 and in 32 with every larger delta, the same as the rule alone;
under the registered tie rule delta became "never", so the hybrid is the evidence rule and H1
could not be supported.

| Hypothesis | Estimate | 95% interval | Supported |
|---|---|---|---|
| H1 success, hybrid minus chosen rule | 0.000 | [0.000, 0.000] | no |
| H2 disruption, hybrid minus chosen rule, below 100 m3 | 0 m3 | [0, 0] | yes |
| H3 success, plain selector minus chosen rule (two-sided) | -0.017 | [-0.083, 0.033] | no |
| H4 success, safeguarded selector minus chosen rule (two-sided) | -0.050 | [-0.133, 0.017] | no |

Successes and mean lost flow per episode (m3):

| Policy | All (120) | Incidents (60) | False alarms (60) | Lost flow, all |
|---|---|---|---|---|
| Evidence rule (chosen; equals the hybrid) | 72 | 12 | 60 | 64 |
| Fallback rule | 68 | 16 | 52 | 372 |
| Stage 3 rule | 70 | 10 | 60 | 7 |
| Selector v6, plain | 70 | 12 | 58 | 317 |
| Selector v6, safeguarded | 66 | 8 | 58 | 156 |
| Runbook, block and restart | 50 | 16 | 34 | 519 |
| Monitor | 60 | 0 | 60 | 25 |
| Hindsight ceiling | 76 | 16 | 60 | |

Only 16 of the 60 incident episodes were winnable by any action; in the rest the harm happened
before the response. The evidence rule won 12 of those 16 and every false alarm. The fallback rule
won all 16 winnable incidents and lost 8 false alarms to envelope breaches during restarts.

### Reading

* Giving the selector the evidence the rule uses, and training it on false alarms as well as
  incidents, did not make it beat the evidence rule. On calibration no override threshold added a
  success, so the registered hybrid fell back to the rule.
* On the test campaign neither the plain nor the safeguarded selector differed measurably from
  the evidence rule, and both caused more disruption (317 and 156 m3 per episode against 64).
* At a 50% false-alarm share the evidence rule came within 4 successes of the hindsight ceiling
  with low disruption, consistent with the stage 5 break-even estimate.
