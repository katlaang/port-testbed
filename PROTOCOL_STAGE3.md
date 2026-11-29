# Stage 3 protocol: noise, physics-consistent faults, a rule baseline and cranes (registered)

Status: registered before any stage 3 data was collected. Its SHA-256 is in
`PROTOCOL_STAGE3.sha256`; `protocol_stage3.json` records both plan digests and the SHA-256 of
every stage 3 module and of the shared laboratory modules. The runner refuses to run if any of
them changes. Stage 3 was designed after the stage 2 results were known; it addresses
weaknesses they exposed, and is reported as a separate study.

## Why stage 3

Stage 2 left four questions open. Its silent faults were built to violate physics, so a
physics-based gate catching them was partly true by construction. It had no sensor noise, so
the gate's false-rejection cost was not measured. The selector abstained on faulted inputs
because of a training-range artifact (it never saw fewer than 24 reefers). And there was no
baseline without learning. Stage 3 adds measurement noise, four faults that are consistent with
the physical models, count-robust features, a deterministic rule baseline, and two
ship-to-shore cranes on OPC UA.

## Laboratory additions

* Two cranes (STS1, STS2), each lifting a container every 120 s of process time, with an
  overload interlock (limit 41 t). Containers weigh 8 to 34 t, except a configuration-specific
  4 to 10% that weigh 42 to 55 t. Lifting a container heavier than 41 t breaches the safety
  envelope. Motor current is 50 A plus 20 A per tonne per metre per second of hoist speed.
* OPC UA server with one object per crane (load, hoist speed, motor current, overload limit,
  counters, unit serial; every measurement carries a source timestamp) and an overload-limit
  method under an Operations object and an Engineering object. The Engineering method is
  refused while the engineering path is blocked.
* A third incident type: the engineering workstation raises both cranes' overload limits to
  65 t.
* Deterministic Gaussian measurement noise on tank levels and flows, reefer temperatures, crane
  loads and motor currents, at one of three registered levels per configuration (`plan_v3.py`).
  Configuration read-backs and counters are not noisy. The oracle reads true values.

## Plans

* Training campaign: plan seed 20261213, 60 configurations, 2 repeats, all five actions: 600
  arms. Configurations 0 to 39 train, 40 to 59 calibrate.
* Test campaign: plan seed 20261214, 30 configurations, 3 repeats, all five actions, with every
  condition collected in each episode's monitor-only arm: 450 arms. Fault placement seed 20261215.
* Factors are balanced over incident type (3), persistence (2) and noise level (3); a planned
  cargo change alternates. Smoke seed 999 is excluded.

## Conditions (`faults_v3.py`)

clean; spoofed (crude, as in stage 2, plus a crane reporting a hoisted load with idle current);
and four physics-consistent faults: replay_fresh (pre-incident values with current clocks,
timestamps and counters), offset_bias (T1 level -1.5 m, every reefer -3 C, crane loads -8 t with
current recomputed), config_mask (configuration read-backs show golden values), and
consistent_spoof (masked configuration plus a consistent nominal picture: frozen tank levels
with equal flows, reefers at their manifest temperatures, crane loads capped at 35 t with
current recomputed).

## Gates (`gates_v3.py`), registered tolerance multiplier k = 3

Syntactic (stage 2 checks plus crane presence, range and freshness); consistency (plus mass
balance, reefer thermal bound, crane current model and inventory serials, with tolerances that
scale with the documented noise); control (plus the controllers' own rules applied to reported
values). The evaluation also reports rejection rates for k in {1, 2, 3, 4, 6}.

## Selector and rule

Selector v3: the stage 1 specification (`train_v3.py`) with the features in `features_v3.py`
(fractions instead of counts; crane features), trained on the training campaign and frozen
with its SHA-256 before the test campaign is scored. Rule: if any configuration read-back
deviates from its golden or manifest value, restore; also block the engineering path unless a
cargo change is planned (`features_v3.rule`). Both receive what the production collector passes
on (`normalize_v3`); with no usable telemetry they recommend no action.

## Policies (offline evaluation against the executed arms)

AI_clean, AI_naive, rule_clean, rule_naive; each of the selector and the rule behind the
consistency gate or the control gate with the runbook (block and restore) as fallback; runbook;
monitor.

## Hypotheses

Configuration-level rates, 95% bootstrap intervals over the 30 test configurations (10,000
resamples, seed 2026121399); supported if the interval excludes zero in the stated direction.

* H1 (primary). The consistency gate admits physics-consistent collections more often than crude
  spoofed ones (admission over the four physics-consistent conditions minus admission under
  spoofed).
* H2. Under noise, the consistency gate rejects crude spoofed collections more often than clean
  ones.
* H3. Under config_mask, the control gate rejects more collections than the consistency gate.
* H4 (two-sided). On clean telemetry, the rule's success rate differs from the selector's.
* H5. Over the four physics-consistent conditions, the rule behind the control gate with the
  runbook fallback succeeds more often than the ungated rule.

Also reported: per-condition gate outcomes and rejection rates, the tolerance sweep, decision-
change rates of the selector and the rule, selector abstention reasons, rule actions, outcomes
for every policy and condition, and the hindsight ceiling.

## Integrity

No arm or episode is excluded for its outcome; incomplete episodes are reported. Infrastructure
re-runs are logged. Test records are not scored before the selector digest is recorded.
Negative results are reported. Raw records are kept as workflow artifacts.
