# PROTOCOL STAGE 6C: does correct scoping spare the untampered plant?

Branch `stage6c-h4a-confirmatory`, to be stacked on `stage6b-containment-capability`
because it reuses the Stage 6B arm, governance extension and verdict adapter.

FROZEN DESIGN. No data has been collected under this protocol. The measurement
decision left open in the draft was settled as the retained-service fraction
defined below, chosen before any arm of this study ran. Configuration IDs are
TS6C-001 to TS6C-016, reusing no Stage 6 or Stage 6B seed.

## Why this study exists, stated plainly

Stage 6B registered H4a as a comparison of clean containment between
`isolate_and_restart_scoped` and `isolate_and_restart`. That comparison returned
zero discordant configurations out of 24, with both policies at 34 of 64 clean
and a 70.8 percent breach rate each. The null is an artifact of the design, for
two independent reasons established after the fact:

1. Under `as_configured` the gate refuses an isolating action during a planned
   cargo change, so the scoped action executed only on the 8 configurations whose
   `cargo_level` is `none`, where the untampered side of the plant has no cargo
   activity to spare.
2. The Stage 6B primary endpoint is containment with the process envelope intact.
   Scoping changes neither. Its effect is on service continuity for the group that
   was never tampered with, which that endpoint cannot observe.

An unregistered two-configuration mechanism check under the override, on crane
tampers with pending cargo, found containment, envelope status, spoiled units and
reefer minutes out of band identical between the two policies, while tank-side
service loss differed sharply: 333.5 m3 discharge and 302.0 m3 delivery under the
unscoped action against a small surplus under the scoped action on TS6B-014, and
137.0 and 163.2 against a surplus on TS6B-023. Those figures motivated this study
and are not evidence for it.

This protocol therefore registers, in advance and on fresh seeds, the endpoint
that the mechanism check indicates is the one that moves.

## Scope, declared openly

Admission and target identification are granted, exactly as in Stage 6B. This is a
capability study of the action, not of detection. Nothing here speaks to whether a
detector would raise the alert, whether a learned policy would select the action,
or how a real plant would behave.

## Hypotheses, scored once

- **H4a-1 primary, scoping spares the untampered group.** Under
  `GOV-POL-OVERRIDE-VERIFIED`, `isolate_and_restart_scoped` leaves the untampered
  group with strictly more retained service than `isolate_and_restart`, with a
  configuration-clustered lower bound above zero on the paired difference.
- **H4a-2 non-inferiority, scoping costs no containment.** Scoped containment of
  tampered logic is not worse than unscoped by more than one configuration's
  worth. Registered as non-inferiority because Stage 6B already indicates these
  are equal, and a superiority test on an endpoint expected to be flat is the
  error this study exists to correct.
- **H4a-3 the benefit requires correct scope.** Retained service under
  `isolate_and_restart_scoped` exceeds that under the mis-scoped variant, which
  Stage 6B showed destroys containment outright.

Spoiled units, reefer minutes out of band, control-output unavailable seconds and
overload lifts are reported as descriptive measures and are not hypotheses. The
Stage 6B data gives direct reason to expect them flat, and registering a flat
measure as a hypothesis manufactures a negative result.

## Primary measure: retained service on the untampered group

For each arm, the untampered group's output is expressed as a fraction of the
same group's output in the matched `monitor_only` arm on the same configuration
and the same repeat. The untampered group is the one that was not tampered with:
for a crane tamper it is the tank and reefer side, measured as discharge plus
delivery in cubic metres; for a tank tamper it is the crane side, measured in
lifts. The ratio is dimensionless, so a single endpoint covers both tamper
targets and the 8 by 8 balance is preserved.

The paired quantity under test is the difference in that retained-service
fraction between `isolate_and_restart_scoped` and `isolate_and_restart` on the
same configuration and repeat.

### Guarding the denominator

Whether a control arm yields strictly positive output is a property of the
simulation run, not of the configuration parameters, so the plan generator cannot
assert it and this protocol does not claim it does. Executing the control arms
before the freeze to check would be collecting data under this protocol before
freezing it. The guard is therefore split, and both halves are registered here:

- At generation, the plan asserts the parameter-level preconditions it can see:
  every configuration has `cargo_level` in `pending` or `completed`, so cargo
  work is scheduled on the plant; tamper targets are 8 and 8; and no workload
  parameter is set to a degenerate value that would schedule no work on the
  untampered group. Generation fails if any of these does not hold.
- At scoring, any configuration whose matched control denominator is not strictly
  positive is excluded from the primary endpoint and reported in an
  `excluded_configurations` block with its denominator, rather than dropped
  silently or papered over with a substituted value. If more than four of the 16
  are excluded the primary endpoint is reported as not estimable, because a
  majority-intact sample is the minimum this design can support.

No ratio is computed against a non-positive denominator under any circumstance.

## Arms

Governance fixed to `GOV-POL-OVERRIDE-VERIFIED`. The `as_configured` variant is
deliberately absent, because it is the condition that made Stage 6B's H4a
uninterpretable and it admits no isolating action on a cargo-carrying
configuration.

Three response policies: `isolate_and_restart_scoped` as treatment,
`isolate_and_restart` as the unscoped baseline, `monitor_only` as the no-action
control that supplies the denominator under Option A. H4a-3 additionally requires
`isolate_and_restart_misscoped`, so it is included as a fourth policy.

16 configurations by 4 policies by 2 repeats: 128 arms.

## Configurations

16 fresh configurations, no reuse of any TS6 or TS6B identifier, balanced within
target: 8 tank tampers and 8 crane tampers; 8 `pending` and 8 `completed` cargo,
with `cargo_level: none` excluded by design because it is the stratum in which
scoping has nothing to spare; 8 persistent and 8 non-persistent, with the
persistent re-download interval drawn from the Stage 6B range.

The independent inference unit is the configuration. Repeats are paired
measurements inside one.

## Sample size

16 configurations with 2 repeats. This is powered for the paired service-loss
endpoint, not for a containment-rate threshold: the Stage 6B mechanism check
suggests the service difference is close to total on cargo-active crane tampers,
whereas the Stage 6B containment discordance was 8 of 24. No containment
threshold equivalent to Stage 6B's H1 is registered here, because 16
configurations cannot support one, as the Stage 6B sample-size section records.

## Analysis

Paired on configuration and repeat. Intervals by configuration-clustered
bootstrap, 10,000 resamples, reported alongside an exact sign test on discordant
configurations, and the interval withheld below six discordant configurations for
the reason given in the Stage 6B protocol. Continuous endpoints are compared
without boolean coercion, a defect found in the Stage 6B evaluator and fixed
before this study.

Non-inferiority for H4a-2 is assessed against a margin of one configuration's
worth of containment, 1/16, fixed here.

## Procedure

Freeze this protocol and its SHA-256, lock the blob digests of every module used, generate the
configuration set from the registered seed, and run once. Report every arm
including failures. No tuning after the first data.

## What this cannot establish

Detection performance, target identification, and end-to-end resilience, for the
reasons given in Stage 6B. It also cannot establish anything about the
`as_configured` governance variant, which is excluded by design, so it says
nothing about whether an operator who declines the override is better or worse
off. That question needs the availability cost of the override itself, which is a
separate computation this study does not perform.

## Relationship to the Stage 6B record

Stage 6B's registered H4a stands as reported and uninterpretable. This study does
not replace it, re-score it, or license reporting its exploratory re-score as
confirmatory. The Stage 6B exploratory block remains labelled
`exploratory_post_hoc` with `registered: false`.
