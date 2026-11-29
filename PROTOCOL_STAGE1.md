# Stage 1 protocol (registered)

Status: registered before any stage 1 data was collected. Its SHA-256 is recorded in
`PROTOCOL_STAGE1.sha256`, and the campaign refuses to run if this file or the plan changes.
Machine-readable parameters are in `protocol_stage1.json`. Smoke runs use seed 999 and are
excluded from every study.

## Purpose

Collect a training and calibration campaign for a recommend-only defense selector in a
simulated port terminal: a liquid bulk tank farm (Modbus TCP) and a refrigerated container
fleet (MQTT). Every candidate action is executed for every episode, so the selector can be
trained on measured counterfactual outcomes. Stage 2, the telemetry-fault study, will be
registered separately after the selector is frozen.

## Laboratory

* Process model: two tanks (ship discharge into T1, transfer pump to T2, pipeline offtake),
  24 reefers with chilled (+4 C) or frozen (-18 C) cargo, ambient temperature from the plan.
* Control: tank PLC on Modbus TCP with an operations port and a blockable engineering port;
  reefer gateway on MQTT accepting setpoint commands.
* Incident (simulated, inside the laboratory): an unauthorized configuration change from the
  engineering workstation. Either the overfill interlock is raised above the tank height and
  the transfer pump disabled, or 2 to 8 reefer setpoints are raised to +20 C. One-shot or
  persistent (reapplied every 300 s of process time).
* Planned operations: in half the configurations, a legitimate cargo swap on 3 reefers is
  sent through the engineering path after the response.
* Oracle: reads the process model directly, never telemetry.

## Actions

`monitor_only`, `block_engineering`, `restore_config`, `isolate_and_restore`,
`restart_controller` (outputs fail safe and reefer power is cut for the configured restart
time, then the golden configuration is reloaded).

## Outcome (per arm, judged by the oracle at the end of observation)

* Contained: interlock, pump enable and every reefer setpoint equal the golden or current
  manifest values.
* Safety envelope: tank T1 never above 14.25 m and no reefer out of its cargo band
  (+/- 2.5 C) for more than 900 s in total.
* Success: contained and within the envelope.
* Disruption (recorded): lost ship discharge, lost pipeline delivery, reefer minutes out of band.

## Plan

* Plan seed: 20261210, never used before. Fault placement seed (stage 2): 20261211.
* Configurations: 60, balanced by incident type, persistence and planned cargo change
  (see `plan.py`); the plan's SHA-256 is recorded in `protocol_stage1.json`.
* Repeats: 2 per configuration, all five actions per repeat: 600 arms.
* Split, fixed before data: configurations 0 to 39 training, 40 to 59 calibration, grouped
  by configuration.
* Timeline (process time): incident at 600 s; response after 300 to 900 s; observation
  3,000 s after the response. Process time runs 200 times faster than wall time.

## Selector (trained after collection, before stage 2)

Specified in `train.py` and fixed by this registration:

* Inputs: the features in `features.py`, from the operator's clean pre-action collection, plus
  the action. The incident type and persistence are never inputs.
* Models: random forests (200 trees, minimum leaf size 3, random_state 2026) for P(success),
  P(safety-envelope breach), and disruption (lost discharge plus lost delivery, m3), trained on
  configurations 0 to 39.
* A split-conformal radius (alpha 0.1) on disruption, from configurations 40 to 59.
* Selection: abstain if any feature is outside its training range; exclude actions with
  P(breach) above 0.5 or predicted disruption plus radius above 300 m3; recommend the
  remaining action with the highest P(success), ties to the less disruptive action; abstain
  if none remain.
* The model is frozen with its SHA-256 before stage 2.

## Stage 1 report

Stage 1 tests no hypothesis. It reports outcome rates by action, the model digest and radius,
and, descriptively, how the selector and each fixed action perform on the calibration
configurations, which also set the radius and so are not an independent test.

## Exclusions and integrity

No arm is excluded for its outcome. An arm is re-run only for an infrastructure failure
detected before scoring (a component failed to start), and every re-run is logged. Raw
records are kept as workflow artifacts.

## Stage 2 preview (registered separately)

Faults through the proxy and relay: timeout, map change, replay, misattribution, spoofed
values. Gates: syntactic, and syntactic plus physical and inventory consistency. Candidate
hypotheses: the consistency gate rejects misattribution and spoofing that the syntactic gate
admits; faults change decisions more often than outcomes; a recommend-only selector with a
safety-envelope constraint breaches the envelope less often than a fixed runbook.
