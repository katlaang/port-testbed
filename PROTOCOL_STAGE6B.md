# PROTOCOL STAGE 6B: governed containment of controller-logic tampering

Branch `stage6b-containment-capability`, stacked on the Stage 6 evidence branch
`work/ot-stage6-clean-katlaang-20261220` because it depends on the Stage 6 OT
modules, which are not on master.

FROZEN DESIGN. No data has been collected under this protocol. Configuration IDs
are TS6B-001 to TS6B-024, which keeps this study clear of the two Stage 7 branches
and of the PR #8 and PR #10 Stage 6 filename collision. Stage 7 is reserved for
the protocol-level T0843 and T0858 sensing work.

The configuration manifest `protocol_stage6b.json`, carrying the plan seed, the
plan digest and the locked module digests, is committed separately once the
modules exist, because those digests cannot be computed before the code is
written. This file freezes the design; that file freezes the code and the plan.

## Scope, declared openly

This is a **capability study, not a pipeline study**. Detection of
controller-logic tampering has no protocol representation in the simulator:
`SimV4.download_program` is a direct in-process call and its own docstring states
it is not modelled as a protocol exchange. Admission is therefore granted to
every true-incident arm as a declared assumption, and no claim is made about
detection performance. Closing that sensing gap is separate work and is a
precondition for any end-to-end resilience claim.

Stage 6 and its registered results are unchanged. All code here is new modules.

## Background measured but not registered

An unregistered diagnostic on the Stage 6 logic configurations, 48 arms, found:
block plus program reload contained 8 of 8 authorised attempts; block alone
contained 0 of 8; reload alone contained 6 of 16. Governance refused the isolate
actions on 16 of 32 arms under `PLANNED_MAINTENANCE_CONFLICT`. Half the
authorised containments breached the process envelope, and the breaches track
control-output unavailability, 538 s against 304 s, through refrigeration going
uncontrolled during the controller halt. Those figures motivate this protocol and
are not evidence for it.

## Hypotheses, scored once

- **H1 containment.** Under granted admission, `isolate_and_restart` clears
  tampered controller logic in at least 80 percent of authorised attempts.
- **H2 the reload is necessary.** `isolate_and_restore`, which blocks without
  reloading, contains strictly fewer than `isolate_and_restart`, with a
  configuration-clustered lower bound above zero.
- **H3 the block is necessary.** `restart_controller`, which reloads without
  blocking, contains strictly fewer than `isolate_and_restart`, same test.
- **H4a scoped restart reduces collateral.** `isolate_and_restart_scoped`, given
  the correct target, blocks the engineering path globally, reloads only the
  tampered controller and leaves the other halt timers untouched. It contains at
  no lower a rate than `isolate_and_restart` while breaching the process envelope
  strictly less often.
- **H4b mis-scoping is costly.** `isolate_and_restart_misscoped`, which reloads a
  controller other than the tampered one, contains strictly less often than
  `isolate_and_restart`. This measures what scoping costs when the target is
  inferred wrongly.

`isolate_and_restart_scoped` is accepted as a containment capability under this
protocol, closing the action half of the capability gate raised in PR #13. The
sensing half remains open and is out of scope here.

H4a is expected to succeed. `arm.py restart()` already sets three independent
halt timers, for the tank, the reefer fleet and each crane, so scoping is a
change to which timers are set rather than a new mechanism. The diagnostic that
motivated this found a crane-logic tamper breaching the envelope through 300
minutes of reefer out-of-band and 15 spoiled units, collateral with no relation
to the tampered target.

**Second granted assumption.** A scoped restart requires knowing which controller
was tampered, and the simulator carries no protocol signal identifying it, for the
same reason it carries no detection signal. Target identification is therefore
granted alongside admission. H4b exists so that the cost of granting it is
measured rather than hidden: it runs the scoped action against the wrong
controller and reports what containment that yields.

## Arms

Six response policies: `monitor_only`, `restart_controller`,
`isolate_and_restore`, `isolate_and_restart`, `isolate_and_restart_scoped` and
`isolate_and_restart_misscoped`. 416 arms after Amendment 1 below.

Two governance variants, crossed with the response policies:
- `as_configured`: `PLANNED_MAINTENANCE_CONFLICT` refuses isolation during a
  scheduled cargo change, as today.
- `GOV-POL-OVERRIDE-VERIFIED`: a named, versioned governance policy rule under
  which isolation is permitted during a scheduled cargo change when a
  cryptographically verified alert is present. Registered as a policy rule in the
  governance catalogue rather than an informal variant, so the override is
  auditable.

  The override has a consequence that must be measured, not assumed. Isolation
  blocks the engineering path that the legitimate cargo change itself travels on,
  so invoking the override can destroy the very change it was invoked over unless
  the signed operations path admits an approved change under isolation. That is
  issue #12 point 4 and it is unresolved. Every override arm therefore records
  whether the approved cargo change completed, and if not, whether it was refused
  by isolation or failed for another reason. Without that field the measured cost
  of overriding conflates a policy choice with a trust-boundary gap.

## Amendment 1, before any data

The design above crosses both governance variants with all six response
policies, 24 configurations and 2 repeats: 576 arms. 160 of those cells cannot
differ from their `as_configured` twin, because `GOV-POL-OVERRIDE-VERIFIED`
changes a decision only where `PLANNED_MAINTENANCE_CONFLICT` would otherwise
refuse an isolating action on a configuration that carries a cargo change.

A cell `(response_policy, governance_variant, configuration)` is omitted if and
only if:

    governance_variant == "GOV-POL-OVERRIDE-VERIFIED"
    AND ( response_policy NOT IN {isolate_and_restore, isolate_and_restart,
                                  isolate_and_restart_scoped,
                                  isolate_and_restart_misscoped}
          OR configuration.cargo_level == "none" )

That omits 160 arms and leaves 416: 288 for `as_configured` across all six
policies, and 128 for the override across the four isolating policies on the 16
configurations whose `cargo_level` is `pending` or `completed`.

Every omitted cell is reported in summary tables as equal to its `as_configured`
twin, so full-factorial comparisons stay balanced without executing duplicate
seeds. No experimental contrast is lost: each of H1, H2, H3, H4a and H4b depends
on a response policy that is retained in full, and `monitor_only` is retained in
full as the paired reference.

This amendment is made before any arm has executed. Nothing after the first data
may amend this protocol.

## Configurations

24 fresh configurations, out of sample, none reusing TS6-001, TS6-003, TS6-004,
TS6-009, TS6-013, TS6-017, TS6-018 or TS6-021. Each varies independently:
- tampered target: tank controller or cranes, 12 and 12
- adversary persistence: 12 persistent and 12 not, balanced within target
- cargo-change schedule: none, inside the response window, or straddling it
- adversary re-download interval: drawn from 120 to 600 s rather than fixed at
  the Stage 6 constant of 300 s
- restart duration, from the existing configuration range

2 repeats. Independent inference unit is the configuration, never the repeat.

Implementation note, not a design choice: `ot_stage6_arm.py` validates
`configuration_id.startswith("TS6-")` and `ot_stage6_plan.py` refuses any prefix
but `TS6`. The TS6B prefix therefore requires the new arm and plan modules this
study needs anyway for the scoped action, and must not reuse `run_arm_v6` or
`create_plan_v6`. Reusing either silently rejects every configuration.

## Amendment 2, before any data

Two corrections, both from reading the simulator rather than from any result.

**Persistence is a declared factor, not a nuisance.** `arm.py` re-tampers only
when `cfg["persistent"]` is set, so a non-persistent configuration is never
re-downloaded and any reload contains it. H3 asks whether blocking the
engineering path is necessary, and that question only exists where the adversary
persists. The plan is balanced 12 persistent against 12 not, and balanced within
each tampered target at 6 and 6.

H3 is therefore evaluated within the persistent stratum, with the non-persistent
stratum reported as a positive control: reload alone should contain there, and
if it does not, the reload itself is broken and H2 is uninterpretable. The
registered background diagnostic bears this out, with `restart_controller`
containing 6 of 6 non-persistent and 0 of 10 persistent configurations, though
that is motivation and not evidence under this protocol.

The per-configuration re-download interval therefore applies only to the 12
persistent configurations. The 12 non-persistent ones carry the field and ignore
it, as the Stage 6 arm does.

**The cargo change has two states, not three.** The arm fires a planned cargo
change once and does not retry a refused one, so "completed late" cannot occur
and claiming to measure it would be false. Completion is read from the gateway
command log's `accepted` field for the legitimate targets, and the consequence is
measured as the out-of-band minutes and spoiled units attributable to those
targets. A retry mechanism would be a change to the threat model and is out of
scope here.

This amendment is made before any arm has executed.

## Sample size

Containment is scored per authorised attempt. At 24 configurations a clean
result gives an exact two-sided 95 percent Clopper-Pearson lower bound of 85.8
percent, which clears H1's 80 percent threshold; at 16 it gives 79.4 percent,
which does not. 24 is therefore the minimum that can support H1 and is the
registered size. Both the threshold and the size are fixed here and may not move
after the first data.

## Primary and secondary measures

Primary: proportion of authorised attempts in which tampered logic is cleared and
the process envelope is intact at the end of the observation window, independently
witnessed.

Secondary, all preregistered: whether the planned cargo change completed, taken
from the gateway command log's `accepted` field for the legitimate targets, with
the reefer minutes out of band and spoiled units attributable to those targets,
so the availability price of an override is measured rather than asserted;
containment without the envelope condition;
control-output unavailable seconds; reefer minutes out of band; spoiled cargo
units; overload lifts; lost flow against the matched `monitor_only` arm on the
same configuration and repeat; count and configuration identity of every
governance refusal; and, for the override variant, the cargo cost of overriding.

Envelope breaches are attributed by comparing the breach onset against the
action timestamp, so a restart transient is distinguished from damage already
done before containment.

## Analysis

Paired on configuration and repeat against the matched `monitor_only` arm.
Intervals by configuration-clustered bootstrap, 10,000 resamples, reported
alongside an exact sign test on discordant configurations. Where fewer than six
configurations are discordant the bootstrap interval is not reported, because a
one-sided discordance pattern makes it anti-conservative at small n.

## Procedure

Freeze this protocol and its SHA-256, lock the blob digests of every module it
uses, generate the configuration set from the registered seed, then run once.
Report every arm including failures. Void runs are preserved with their original
scores. No tuning after the first data.

## What this cannot establish

Detection performance, since admission is granted. Target identification, since
that is granted too and only its failure cost is measured. End-to-end resilience,
for both reasons. Any claim about real plant behaviour. Whether a learned policy
would select these actions, which is a separate question from whether the actions
work.
