# PREDICT-SHIELD OT Stage 6: governed closed-loop resilience feasibility experiment

**Registration status:** FROZEN only when `PROTOCOL_STAGE6.sha256`, `protocol_stage6.json`, the locked code blobs and model digest all match. A protocol file alone is not an executed experiment.

**Date:** December 20, 2026. **Environment:** operator-controlled simulated port terminal, with Modbus TCP, MQTT and OPC UA. No physical industrial site or production device is authorized.

## Purpose and scientific scope

Registered Stages 1–5 measured telemetry faults, rules, controller-program incidents, learned policy choices and false-alarm disruption. They did not run authenticated alerts through an operationally bounded action and complete independent verification together. This is a new **feasibility** study of that coupled pipeline, not a confirmatory superiority study.

The frozen learned comparator is the Stage 4 selector `selector_v4.joblib` from Actions run `47048174143`, SHA-256 `06d9de02aa279b78a0a9d6a819c95e92a2eba2af19ec3df8392e22197f895994`. It is not trained or calibrated on Stage 6 test outcomes. The primary deterministic comparator is the existing Stage 4 **evidence rule**, frozen before this campaign. A monitor-only policy is the secondary control.

## Trial population and intervention

Create 24 **new independent configuration IDs** `TS6-000` through `TS6-023`, fixed plan seed 20261220. Four configurations per five incident families (interlock override, reefer tamper, crane overload override, tank PLC logic tamper and crane program tamper); four have no tampering but receive deliberately injected, authenticated false alerts. The latter are artificial negative controls, **not empirical detector false positives**. Planned cargo changes and sensor noise follow the Stage 4 generator; incident and program conditions are not rescored from previous studies.

For every configuration, run two technical repeats of each of three policies: frozen Stage 4 learned selector behind the same gate; Stage 4 evidence rule behind the same gate; and monitor-only. 24 × 2 × 3 = **144 arms**, run in 12 fixed shards. The **configuration**, not an arm or repeat, is the independent analysis unit. No repeat is interpreted as an independent operator.

One result is scored per selected policy and simulated physical run, not offline lookup of counterfactual actions from six existing action arms. The selected action is applied to the actual simulated process through the laboratory's registered action functions.

## Alert source and governance

An isolated laboratory observer reads pre-action protocol observations. A deterministic anomaly rule proposes alerts from observed configuration deviations or controller-rule inconsistencies; it has no access to incident labels, oracle truth or future action results. A separate simulated sensor identity signs the alert and the raw-observation SHA-256 digest using an ephemeral Ed25519 key. Intake verifies registered source identity, registered simulated target, expiration, age, signature, raw observation digest and replay protection. Every false-alert negative control is specifically labeled as **injected**.

The learned selector may propose only cataloged actions; it never signs alerts, approvals or results. The gate checks target registration, observation freshness and integrity, measured maintenance conflicts, and conservative pre-action service-impact estimates. Automatic tier: registered simulated engineering-path block. Approval tier: configuration restoration, simulated restart or impactful isolation. A **simulated operator-approval fixture** signs each approved consequential action; it does not represent a real human authorization, and its availability is equal across policies. Missing or invalid approval blocks execution. Unavailable evidence must not trigger an invented action. Actions always execute against loopback simulated services.

## Independent post-action outcome and scope

A separate process sampler reads direct digital-twin physical and enforcement state, not the model's output or the executor acknowledgment, including all registered tanks, reefer IDs, cranes, controller-program state, engineering-path blocks, safety maxima, production flow and refrigeration excursions.

The availability witness samples simulated stopped control outputs throughout the response window. It measures **controller-output unavailable seconds**, not real hardware uptime, network endpoint reachability or a human-visible outage. Missing samples, unobserved registered assets and missing actual process limits cause an INDETERMINATE result. An independently observed safety or security failure causes NOT_VERIFIED. A verified result requires all scoped security conditions contained, safety envelope preserved, actual lost flow ≤ 1,500 m³, sampled simulated controller-output unavailability ≤ 600 process seconds, and complete fresh scope evidence.

NO model or executor self-report can satisfy verification. Signed approval does not prove that the change worked. Monitor or escalation alone does not count as a security resolution. Operator safety consequences caused by response to false alerts remain counted.

## Prespecified hypothesis and analysis

**Primary estimation target (two-sided):** percentage-point difference in independently VERIFIED within-budget incident resolution between the governed learned selector and the governed evidence rule. Average paired episode successes within each independent incident configuration, then average configuration-level differences. Use a **configuration-cluster bootstrap** (10,000 resamples, seed 20261221) and report signed point estimate and 95% percentile interval. Because there are only 20 incident configurations, treat this as an estimation-focused feasibility study; there is **no confirmatory AI superiority claim**.

**Secondary, descriptive:** incident detection/admission fraction per policy, denied and prohibited actions, verifier abstentions, safety breaches, process-output unavailability, service flow loss, spoilt cargo, invalid or stale alerts, false-alert intervention frequency, unapproved intervention attempts, and false VERIFIED claims. Denominators must include all relevant raw arms. Report both direct outcome and independently verified outcome. Report the 4 intentionally injected false-alert configurations separately from the true incidents. No decision threshold, false-alarm mix, trained model, sample or baseline may be changed after viewing test outcomes.

## Research integrity and missingness

The same policy code and simulation code must pass hash checks; the plan digest, registration protocol hash, source Git blob digests and model SHA-256 are mandatory. The runner must reject altered code, malformed signatures, unknown targets, action proposals outside the catalog, source mismatches and unregistered plans. The scorer must reject incomplete or duplicate arms. Every failed/aborted arm remains visible in GitHub Actions logs; no silently omitted runs. Any infrastructure rerun must preserve original records and be disclosed. Engineering smoke uses seed 999123 and configuration `TS6-SMOKE-EXCLUDED`; no smoke outcomes enter the registered sample.

**Output interpretation:** all results are simulated laboratory evidence. Model generalization, cross-sector transfer, OT equipment compatibility, certified safety, and economic impact at operating infrastructure remain unproven. Separate OT-A applicability and OT-B external-dataset detection studies are not covered by this OT-C protocol.

## Sources and history
- [Port-terminal original results](RESULTS.md) and [frozen Stage 4](PROTOCOL_STAGE4.md)/[Stage 5](PROTOCOL_STAGE5.md) protocols.
- [NIST SP 800-82 Rev. 3](https://csrc.nist.gov/pubs/sp/800/82/r3/final).
- [PREDICT-SHIELD project](https://github.com/katlaang/predict-shield).

**A passing CI workflow alone is not evidence of better OT resilience. Judge the signed and independently verified physical outcomes, including negative results.**
