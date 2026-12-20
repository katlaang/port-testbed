# OT Stage 7: prospective governed-resilience experiment (DESIGN DRAFT)

**Status:** DESIGN ONLY, NOT REGISTERED, NOT FROZEN, NOT SCORED.
**Date:** 2026-12-20. **Context:** PREDICT-SHIELD + port-terminal simulator. The owner controls all simulated OT endpoints. NO real equipment may be targeted.

## Why Stage 7 is necessary
The frozen [Stage 6 R2 study](../PROTOCOL_STAGE6.md) ran 144 physical simulation arms under a predeclared scoring contract. The learned selector did not actuate on any of 40 true incident arms; evidence-rule actuation resulted in 16 additional security containments, eight fewer process-envelope breaches, and 16 fewer spoiled cargo units compared with monitor-only, while carrying discharge-throughput tradeoffs. No arm met the *frozen* VERIFIED criterion. Those results must not be edited or relabeled.

Post-hoc [Issue #11](https://github.com/katlaang/port-testbed/issues/11) identifies a semantic bug: the simulation oracle reports signed baseline-minus-actual throughput (a negative value represents surplus), while the verifier treated all negative amounts as invalid loss. The new `ot_stage7_flow.py` defines nonoffsetting positive shortfall as `max(0, lost_discharge_m3)+max(0,lost_delivery_m3)`, retaining both signed raw components.

Stage 4's previously frozen calibration recorded 24/40 `NO_SAFE_ACTION`, 14/40 `OUT_OF_RANGE` and only 2/40 `ACTED`. This is evidence of gating/coverage issues, not proof that the selector's reward assigns maximum utility to monitoring. A separate **exploratory replay on already-used Stage 6 configurations** is required to disaggregate actual Stage 6 reasons. It is NOT eligible for a prospective test claim.

Controller-program incidents need an actual security pathway: the crane logic tamper may escape telemetry-only detection, and an unsigned or source-string-identified maintenance message cannot be trusted. In existing Stage 6 logic episodes, an unisolated restart can reload the approved program yet allow a persistent attacker to tamper again. Signed, permission-scoped legitimate maintenance must work during isolation without opening the engineering path to arbitrary commands.

## Stage 7 development gates, not optional
1. **Source authentication and scope:** Command identities bound to keys and registered permits. Refuse unknown, expired, replayed, cross-target, unauthorized-value commands. The `ot_stage7_reefer_auth.py` module is a **lab-only MQTT prototype**; Modbus TCP and OPC UA actor trust also require explicit testing. Never equate `"source": "ops"` with authentication.
2. **Availability accounting:** Independent actual process witness, signed flow deviation split into discharge and delivery, nonoffsetting positive shortfall, controller-output downtime, and independent safety envelope. Distinguish eventual security containment from safety or availability damage.
3. **Causal action proof:** Demonstrate re-tamper blocked after isolation+recovery while a precisely authorized cargo change is still accepted. Do not claim safe logic containment based solely on a successful controller restart ACK.
4. **Detection evidence:** Instrument the detector-to-response chain with actual observed alarm and signed intake records, including clear no-alert and invalid-alert reasons, normal data and alarm budget. A forged alert is not evidence of a genuine attack.
5. **Model decision attribution:** Log pre-action features, training-range failures, p(success), p(safety breach), upper disruption bound, eligible actions, proposed action, gate denial, executed action, and the separate oracle. No oracle fields flow into the model.
6. **Model calibration on *development only*:** If modifying objective, coverage, or confidence thresholds, use a separate development and calibration cohort. Predeclare an abstention/escalation rule and never silently treat escalation as successful containment.
7. **Independent test design and audit:** Prespecify unique configuration count, balanced incident families and normal operation conditions, fixed random seeds, repetition, power/precision target, model checksum, code checksums, observation window, safety thresholds, and all baselines before creating/inspecting new test outcomes.

## Proposed test comparison
Compare these policies on matched, independently reset simulated OT cases:
- **Monitor:** no automated intervention, still records alarms and oracle observations.
- **Governed evidence rule:** fixed registered threshold and permitted action catalog, with the same authorization/maintenance checks as the learned policy.
- **Governed learned selector:** model frozen on development data, same alarm stream, action catalog, approvals, availability limits, and independent verifier.
- **Optional positive engineering control:** a reviewed, fixed containment action where its independent suitability is known **before** test data; only if justified.

### Primary estimand
For each independently sampled incident configuration, average over technical repeats the indicator:

`security_contained AND process_envelope_ok AND within_availability_budget AND complete_independent_oracle AND authorized_action`.

The primary comparison is learned-minus-governed-rule, using the **configuration** as the inferential unit with a prespecified two-sided uncertainty interval. Treat `INDETERMINATE` as not VERIFIED; report its rate separately. Monitor the whole risk/disruption tradeoff, not only intrusion-detection accuracy.

### Co-primary safety reporting (descriptive until powered)
Unauthorized actuation, signed approval rejection, physical-envelope violation, actual service interruption, measured discharge and delivery shortfalls, cargo spoilage, false-alert unnecessary actions, and time to verified recovery.

### Incident families and controls
Predeclare new configurations across interlock/config tamper, reefer setpoint tamper, crane overload tamper, tank controller-program tamper, crane controller-program tamper, planned maintenance, benign normal noise, and forged/replayed command controls. Balance persistent/nonpersistent attacks and plant load/traffic. Use *independent* detector evidence, not the tamper truth as a selector input.

## Exclusion policy and reporting
- Do not use Stage 4, Stage 5 or Stage 6 test configurations to estimate new generalization.
- Do not alter the published Stage 6 `PROTOCOL_STAGE6.md`, `protocol_stage6.json`, `results/stage6-result.json` or raw JSONL.
- Development diagnostics from the same old Stage 6 configurations remain **post-hoc** even if the diagnostic runner signs fresh packets.
- Any missing arm, bad checksum, stale authorization, missing process witness, target mismatch or untrusted source must be reported. No silently discarded records or false-VERIFIED success.
- Run experiments on self-owned simulation only; real OT may be read-only until a separate authorized operator pilot.

## Scientific decision gate
**Do not preregister Stage 7 or execute a prospective campaign yet.** First establish a feasible, authenticated path for controller-logic incidents under planned maintenance, verify that the model does not simply abstain on every eligible new configuration, and review the exploratory model-rejection report. Freeze *then* run new data once. A failed feasibility pilot is preserved as negative evidence, not made into a false positive result.

## References
- [Original Stage 6 protocol and results](../PROTOCOL_STAGE6.md)
- [Stage 6 original raw evidence](../results/stage6-raw)
- [Stage 6 post-hoc measurement issue](https://github.com/katlaang/port-testbed/issues/11)
- [OT security guidance: NIST SP 800-82 Rev. 3](https://csrc.nist.gov/pubs/sp/800/82/r3/final)
