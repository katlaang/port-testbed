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
