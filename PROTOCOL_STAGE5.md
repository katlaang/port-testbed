# Stage 5 protocol: false alarms (registered)

Status: registered before any stage 5 campaign data was collected. Its SHA-256 is in
`PROTOCOL_STAGE5.sha256`; `protocol_stage5.json` records the plan digest, the frozen stage 4
selector's SHA-256 and the SHA-256 of every stage 5 module and of the stage 4 modules it reuses.
The runner refuses to run if any of them changes. Stage 5 was designed after the stage 4 results
were known and is reported as a separate study.

## Why stage 5

In stage 4 the fallback rule (restart the controllers whenever an incident is under response
and no configuration value deviates) reached the hindsight ceiling on program incidents. Every
stage 4 episode contained an incident, so the rule was never charged for answering a false alarm
with a restart. Stage 5 measures that cost: episodes in which an alert is raised and answered
but nothing was tampered with.

## Design

* Laboratory, actions, oracle and response timing as in stage 4 (`arm_v5.py`). At 600 s nothing
  happens; at the response time the operator answers the alert with one of the six stage 4
  actions. Success means, as in stage 4, every configuration value at its golden or current
  manifest value, every controller on its approved program, and no envelope breach. Blocking the
  engineering path costs a planned cargo change; a restart halts flow and reefer power.
* Plan (`plan_v5.py`): the stage 4 plan generator with every incident replaced by a false alarm
  (plan seed 20261218, 60 configurations, noise levels balanced, a planned cargo change in half),
  2 repeats, all six actions: 720 arms.
* Policies: the frozen stage 4 policies, unchanged: selector v4 (SHA-256
  06d9de02aa279b78a0a9d6a819c95e92a2eba2af19ec3df8392e22197f895994, from workflow run
  47048174143), its plain variant, the stage 3 rule, the evidence rule, the fallback rule, both
  runbooks and monitoring. Nothing is retrained. Each policy sees the pre-action telemetry of the
  episode's monitor-only arm.
* Incident episodes for mixtures: the 120 stage 4 test episodes (workflow run 47043194580),
  re-scored with the same code.

Pre-registration mechanics check: the stage 5 arm was run on the excluded smoke seed (999, 5
configurations, every action; workflow run 47489144461) to check that nothing is tampered with
and that each action's costs arise as described. They did. In those 30 arms no restart breached
the envelope; a restart's cost was lost flow (249 to 612 m3), and blocking the engineering path
failed in one smoke configuration, where it stopped a planned cargo change. That suggests H1 may not be
supported; the hypotheses below were written before the check and were not changed after it.
Smoke records are excluded from every analysis.

## Hypotheses

Configuration-level rates; 95% bootstrap intervals (10,000 resamples, seed 2026120599). For
mixtures, false-alarm and incident configurations are resampled independently and combined with
the stated weight. A one-sided hypothesis is supported if the interval excludes zero in the
stated direction; a two-sided one if it excludes zero.

* H1 (primary). On false alarms, the evidence rule succeeds more often than the fallback rule.
* H2. On false alarms, the fallback rule causes more disruption (lost discharge plus lost
  delivery, m3) than the stage 3 rule.
* H3 (two-sided). In an equal mixture of false alarms and stage 4 incidents, the fallback rule's
  success rate differs from the evidence rule's.

Also reported, for every policy: false-alarm success, breach, disruption, spoiled units, actions
chosen and how often it acted; how often the evidence rule saw a controller-rule violation on a
false alarm; selector abstention reasons; success in mixtures with false-alarm shares 0 to 0.95;
and the false-alarm share at which two policies' success rates are equal (fallback against
evidence, fallback against the stage 3 rule, fallback against monitoring, evidence against the
stage 3 rule), with bootstrap intervals.

## Known limits

The mixture weights are scenarios, not measured alert rates. A false alarm here is an alert with
no tampering behind it; alerts raised by real but harmless changes are not modelled. Incident and
false-alarm episodes come from different campaigns and configurations.

## Integrity

No arm or episode is excluded for its outcome; incomplete episodes are reported. The campaign
runner does not print outcomes. Infrastructure re-runs are logged. Negative results are
reported. Raw records are kept as workflow artifacts.
