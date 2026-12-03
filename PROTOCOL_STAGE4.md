# Stage 4 protocol: incidents that restoring the configuration does not fix (registered)

Status: registered before any stage 4 campaign data was collected. Its SHA-256 is in
`PROTOCOL_STAGE4.sha256`; `protocol_stage4.json` records both plan digests and the SHA-256 of
every stage 4 module and of the shared modules it uses. The runner refuses to run if any of them
changes. Stage 4 was designed after the stage 3 results were known and is reported as a separate
study.

## Why stage 4

In stage 3 a configuration-deviation rule reached the hindsight ceiling on clean telemetry (45 of
90) and beat the learned selector (45 against 9). Every stage 3 incident changed a configuration
value, and restoring the configuration was always one of the available fixes, so the rule's
advantage may only reflect how the incidents were built. Stage 4 adds two incident types in
which the configuration is never changed and restoring it does nothing, and asks whether the
rule's advantage survives, and whether a selector trained on outcomes covers an incident class
that the rule's author did not anticipate.

## Laboratory additions (`process_v4.py`, `sim_v4.py`, `arm_v4.py`)

* The tank-farm controller and the crane controllers run a program that can be replaced. A
  program download from the engineering workstation is refused while the engineering path is
  blocked. It is modelled as a guarded call on the laboratory instance, not as a protocol
  exchange.
* plc_logic_tamper: the engineering workstation downloads a tank-farm program that keeps the
  ship valve open at any level (no high-high interlock) and never starts the transfer pump. The
  trip level and pump-enable values are untouched and read back golden.
* crane_logic_tamper: the engineering workstation downloads a crane program with no overload
  check. The overload limit is untouched and reads back 41 t.
* A sixth action, isolate_and_restart: block the engineering path, then restart the controllers.
  A restart halts every controller for the configuration's restart time and then reloads the
  golden configuration and the approved programs.
* Persistent incidents repeat every 300 s, as in stages 1 to 3, through the same path.
* Oracle: as stage 3, and containment also requires that no controller still runs a tampered
  program at the end of the observation window.
* Crane values are written and read atomically (the confirmed stage 3 fix).

Pre-registration mechanics check: the stage 4 laboratory was run on the excluded smoke seed (999,
10 configurations, every action; workflow run 47042092839) to check that the new incidents and
action behave as described. They did: restoring the configuration never cleared a tampered
program, a restart did, and only isolate_and_restart stopped a persistent download. The check
also showed that at the response time the reported process behaviour broke no controller rule in
any smoke episode, because the tank level had not yet reached the pump start level. That
observation is why two rules for an anticipating engineer are registered (below), one that needs
such evidence and one that does not. Smoke records are excluded from every analysis.

## Plans (`plan_v4.py`)

Five incident types (three configuration incidents from stage 3, two logic incidents), balanced
with persistence (2) and noise level (3) by cycling through a seeded shuffle of the 30
combinations; a planned cargo change alternates.

* Training campaign: plan seed 20261216, 60 configurations, 2 repeats, all six actions: 720 arms.
  Configurations 0 to 39 train, 40 to 59 calibrate.
* Test campaign: plan seed 20261217, 60 configurations (24 logic, 36 configuration), 2 repeats, all
  six actions: 720 arms.

## Policies (offline evaluation against the executed arms of each test episode)

Every policy sees the pre-action telemetry of the episode's monitor-only arm.

* selector: selector v4 (`train_v4.py`), the stage 3 specification trained on the stage 4
  training campaign, with six actions and a disruption allowance of 1,500 m3 (the stage 3 value,
  300 m3, would exclude every restart, whose disruption reaches 1,140 m3 in this plan; the margin
  covers the conformal radius, 105 m3 in stage 3). It keeps the training-range check and the
  breach constraint; an abstention is scored as monitor-only.
  Frozen with its SHA-256 before the test campaign is scored.
* selector_plain: the same frozen models, choosing the highest predicted success with no range
  check and no constraints (sensitivity analysis).
* rule_v3: the stage 3 rule, unchanged.
* rule_evidence (`rules_v4.py`): rule_v3 for configuration deviations; otherwise, if the
  reported behaviour breaks the controllers' own rules (the stage 3 control-gate rules at k = 3),
  restart the controllers, and also block the engineering path unless a planned cargo change
  needs it; otherwise nothing.
* rule_fallback (`rules_v4.py`): rule_v3 for configuration deviations; otherwise restart the
  controllers in the same way, with no evidence required.
* runbook_restore (always isolate_and_restore), runbook_restart (always isolate_and_restart),
  monitor.

## Hypotheses

Configuration-level success rates; 95% bootstrap intervals over test configurations (10,000
resamples, seed 2026120499). A one-sided hypothesis is supported if the interval excludes zero
in the stated direction; a two-sided one if it excludes zero.

* H1 (primary). On logic incidents, the selector succeeds more often than rule_v3.
* H2. On logic incidents, rule_fallback succeeds more often than rule_v3.
* H3 (two-sided). On logic incidents, the selector's success rate differs from rule_fallback's.
* H4 (two-sided). On configuration incidents, rule_v3's success rate differs from the selector's.
* H5 (two-sided). Over all incidents, rule_fallback's success rate differs from the selector's.

Also reported: rule_evidence minus rule_v3 on logic incidents; success and breach counts for
every policy and incident type; actions chosen; selector abstention reasons; how often a
controller-rule violation was visible at the response; the hindsight ceiling and the winning
actions per incident type; and selector_plain minus selector.

## Known limit

Every episode starts with an incident under response; there are no incident-free episodes. A
policy that restarts the controllers whenever no configuration deviates is therefore never
charged for a false alarm here. Results for rule_fallback and for the selector must be read with
that in mind.

## Integrity

No arm or episode is excluded for its outcome; incomplete episodes are reported. The campaign
runners do not print outcomes. Infrastructure re-runs are logged. Test records are not scored
before the selector digest is recorded. Negative results are reported. Raw records are kept as
workflow artifacts.
