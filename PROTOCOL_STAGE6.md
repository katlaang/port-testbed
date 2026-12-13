# Stage 6 protocol: a hybrid of rule and learned selector (registered)

Status: registered before any stage 6 campaign data was collected. Its SHA-256 is in
`PROTOCOL_STAGE6.sha256`; `protocol_stage6.json` records both plan digests and the SHA-256 of
every stage 6 module and of the earlier modules it uses. The runner refuses to run if any of them
changes. Stage 6 was designed after the stage 5 results were known and is reported as a separate
study.

## Why stage 6

In stages 3 to 5 a transparent rule matched or beat the learned selector, and the selector's
safeguards made it abstain in most episodes. Which rule was best depended on the share of false
alerts. Stage 6 asks whether a hybrid that acts by a rule by default, and lets the learned selector
override the rule only when the selector is clearly more confident, improves verified outcomes
over the best rule without more disruption, on an alert stream in which half the alerts are false.

## Laboratory

Unchanged. Incident arms are the stage 4 arms and false-alarm arms are the stage 5 arms
(`arm_v6.py` dispatches between them), with atomic crane reads and writes. Six actions, the
stage 4 oracle and the stage 4 success definition. Because both arms are reused unchanged, no
new mechanics check was run.

## Plans (`plan_v6.py`)

Each plan has equal numbers of incident and false-alarm configurations. Incident configurations
cycle through a seeded shuffle of the 30 combinations of the five stage 4 incident types,
persistence and noise level; false alarms are balanced across noise levels; the order is
shuffled; a planned cargo change alternates.

* Training campaign: plan seed 20261219, 60 configurations, 2 repeats, all six actions: 720 arms.
  Configurations 0 to 39 train, 40 to 59 calibrate.
* Test campaign: plan seed 20261220, 60 configurations (30 incidents, 30 false alarms), 2
  repeats, all six actions: 720 arms. Neither seed has been used before.

## Selector v6 and the hybrid (`train_v6.py`)

* Selector v6 is selector v4 (random forests with 200 trees, minimum leaf 3, seed 2026; split
  conformal disruption radius at alpha 0.1; training-range check; breach at most 0.5; disruption
  allowance 1,500 m3) with one more input: the number of controller-rule violations visible in
  the pre-action telemetry, the evidence the evidence rule uses.
* The hybrid takes the rule's action unless the selector's best admissible action has a
  predicted success at least delta higher than the selector's prediction for the rule's action.
  It keeps the rule's action when an input is outside the training range or no action is
  admissible.
* Two choices are made on the calibration configurations only, by the training run, and frozen
  with the models: the rule (evidence rule or fallback rule, whichever succeeds more often; ties
  go to the evidence rule), and delta from {0.0, 0.1, 0.2, 0.3, 0.5, never} (whichever gives the
  hybrid the most successes with that rule; ties go to the larger value, and "never" counts as the
  largest). If "never" is chosen, the hybrid is the rule and H1 cannot be supported.
* The model, rule and delta are frozen with their SHA-256 before the test records are scored.

## Policies scored on the test campaign

hybrid; chosen rule; evidence rule; fallback rule; stage 3 rule; selector v6 with safeguards
(abstention scored as monitoring); selector v6 plain (highest predicted success, no range check,
no constraints); block-and-restore runbook; block-and-restart runbook; monitoring. Each sees the
pre-action telemetry of the episode's monitoring arm.

## Hypotheses

Configuration-level means over the 60 test configurations; 95% bootstrap intervals (10,000
resamples, seed 2026121399). Disruption is lost discharge plus lost delivery, in m3 per episode.

* H1 (primary). The hybrid succeeds more often than the chosen rule (interval above zero).
* H2. The hybrid's disruption is no more than 100 m3 per episode above the chosen rule's
  (upper bound of the interval below 100 m3).
* H3 (two-sided). The plain selector's success rate differs from the chosen rule's.
* H4 (two-sided). The safeguarded selector's success rate differs from the chosen rule's.

Also reported: success, breaches, disruption and actions for every policy, by incident class
(configuration, program, false alarm); the hindsight ceiling; how often the hybrid overrode the
rule, and how often the override and the rule's action would each have succeeded in those
episodes; selector abstention reasons; the calibration choices.

## Integrity

No arm or episode is excluded for its outcome; incomplete episodes are reported. The campaign
runner does not print outcomes. Infrastructure re-runs are logged. Test records are not scored
before the model digest is recorded. Negative results are reported. Raw records are kept as
workflow artifacts.
