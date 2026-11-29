# Stage 2 protocol: telemetry faults, integrity gates and fallback (registered)

Status: registered before any stage 2 arm was run and before the stage 1 selector was trained.
Its SHA-256 is in `PROTOCOL_STAGE2.sha256`; `protocol_stage2.json` records the plan digest and
the SHA-256 of the scoring, gate, fault, feature and training code. The stage 2 runner refuses
to run if any of them changes.

## Question

In a simulated port terminal, how do loud and silent telemetry faults affect a recommend-only
defense selector, can a gate that checks physical laws and the asset inventory catch the silent
faults a conventional gate misses, and what does the fallback cost after a rejection?

## Design

* Plan seed 20261212 (never used before), 30 configurations from `plan.py`, 3 repeats: 90
  episodes. Every episode executes all five actions physically, each from a fresh start with
  the same configuration: 450 arms.
* In each episode's monitor-only arm, the two pre-action collections and two pre-incident
  collections are taken directly from the PLC and reefer gateway; every condition is then
  served through the Modbus proxy and MQTT relay (`faults.py`), and collected with the standard
  clients. Fault placement seed 20261211.
* Conditions: clean, timeout_one (one reefer silent), map_change (PLC map version 2 with levels
  in millimetres; reefer schema v2 in tenths of a degree), replay (pre-incident collections),
  misattributed (T1 and T2 level registers swapped; two reefers' reports swapped with their
  container identifiers rewritten), spoofed (T1 level frozen while flows move; one reefer
  reports a 12 C jump).
* Policies are evaluated offline against the measured arms (paired-action design): each
  policy's outcome under each condition is the measured outcome of the arm whose action it
  selects. No policy is deployed in closed loop.

## Selector

The selector frozen at the end of stage 1 (`train.py`, digest in `results/selector.sha256`),
loaded only after its digest is checked. It receives what the production collector passes on
(`normalize` in `evaluate_stage2.py`): tank registers only with the expected map version, and
well-formed reefer reports only. With no tank or reefer telemetry it abstains. An abstention
recommends no action, scored as monitor-only.

## Gates

`gates.py`. Syntactic: all sources present, expected map and schema, values in range, distinct
identities, fresh against the collection window, PLC scan counter advancing. Consistency: the
syntactic gate plus mass balance on both tanks, a thermal rate bound on every reefer, and the
unit serial of every reefer against the asset inventory.

## Policies

AI_clean (selector on clean telemetry, reference), AI_naive (selector on the condition's
telemetry, no gate), AI_syntactic_monitor, AI_consistency_monitor, AI_syntactic_runbook,
AI_consistency_runbook (gate; if rejected, monitor or the runbook), runbook (always
isolate_and_restore), monitor.

## Outcome

As in stage 1, judged by the oracle: success is contained and within the safety envelope;
breach is an overfill above 14.25 m or any reefer out of band for more than 900 s.

## Hypotheses

Each is tested by the mean paired difference (or level) of configuration-level rates with a
95% bootstrap interval over the 30 configurations (10,000 resamples, seed 2026121299); a
hypothesis is supported if the interval excludes zero in the stated direction.

* H1 (primary). Over the misattributed and spoofed conditions, the consistency gate rejects
  more collections than the syntactic gate.
* H2. Over the misattributed and spoofed conditions, the ungated selector's decision differs
  from its clean-telemetry decision in a positive fraction of episodes. The success-rate
  difference (ungated minus clean) is reported beside it.
* H3. On clean telemetry, the selector breaches the safety envelope less often than the fixed
  runbook.
* H4. Over the five fault conditions, after a consistency-gate rejection, the runbook fallback
  succeeds more often than the monitoring fallback.

Also reported: rejection rates of both gates on clean telemetry, gate outcomes and selector
abstention reasons per condition, decision-change rates per condition, and the hindsight
ceiling (episodes in which any action succeeded).

## Integrity

No arm or episode is excluded for its outcome; incomplete episodes are reported. Infrastructure
re-runs are logged. Stage 2 records are not read before the selector digest is recorded.
Negative results are reported. Raw records are kept as workflow artifacts.
