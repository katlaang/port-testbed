# PREDICT-SHIELD OT-C Stage 6: Governed Automated Defense (DRAFT)

**Status: engineering protocol draft, NOT preregistered, NOT executed.**
**Date:** 2026-12-20
**Repository:** `katlaang/port-testbed` (extension of registered Stages 1-5)

## Purpose and prior evidence
The previous five experimental stages independently evaluated Modbus, MQTT, and OPC UA industrial simulations, telemetry integrity, controller-program changes, response policies, and false alarms. They do not establish that a complete OT cyber-defense workflow automatically detects, safely contains, and independently verifies an industrial incident. Stage 6 studies this **coupled** outcome rather than rescoring Stages 1-5.

## Primary question and outcome
Can a governed, AI-assisted defense workflow achieve a higher rate of **independently verified, within-budget security resolution** on new simulated port configurations than a frozen preselected rule?

A resolved incident requires: (1) independently established target/condition, (2) action authorized and in catalog, (3) security condition contained at registered scope by deadline, (4) no process-envelope breach, (5) observed legitimate-service disruption within budget, and (6) independent and complete oracle evidence. An escalation alone is NOT counted as resolved. An executor acknowledgment is NOT verification.

**Main contrast:** configuration-clustered paired difference between a frozen governed selector and the preselected strongest development/calibration rule. Choose the baseline before any test scoring. No policy is selected using the held-out outcomes.

## Proposed study design (NOT FROZEN)
- Independent units: **unique test configurations**. Each repeated arm within a configuration is paired technical replication.
- Provisional target: 120 new configurations, two repeats, six existing action arms, at most 1,440 simulated action-arm runs. Finalize power, runtime, condition proportions, and exclusions *before* locking a protocol.
- Separate development, calibration, and test configurations; retain original Stages 1-5 as historical evidence, not fresh test episodes.
- Include configuration and controller-program tampering, coherent spoofing, replay, missing telemetry, true alerts, false alerts, and benign planned maintenance.
- Separate common-stream response comparison from end-to-end detector-to-response performance. Do not use a simulator's true incident label as the input to the selecting model.
- Use only operator-controlled, simulated Modbus/MQTT/OPC-UA processes, never production industrial controls.

## Governance and independent evidence
- **Automatic tier:** a preauthorized boundary action only on a registered simulated target, with fresh authenticated evidence and disruption/maintenance checks.
- **Approval tier:** restoring configuration, restarting a controller, or impactful isolation needs signed, action-target-alert-bound operator approval; approvals must expire and be nonreusable.
- **Prohibited:** unregistered action or target, unauthorized or stale evidence, missing impact estimate, predicted envelope or availability breach, or maintenance conflict.
- **Verifier:** a separately collected process oracle must establish post-action security, equipment safety, scope completeness, downtime and lost-flow/cargo impact. Missing or conflicting evidence is INDETERMINATE. Observed failures are NOT_VERIFIED.
- **Negative controls:** replayed/expired approvals, missing source authentication, false alarms, partial restarts, stale telemetry, lost verifier, rollback failure, and false-assurance attempts.
- **Engineering limitation:** the current Stage 6 bridge does not yet independently measure controller unavailability or prove asset scope completeness; it therefore does not manufacture a VERIFIED outcome.

## Endpoints
Primary: verified within-budget incident resolution per unique configuration. Secondary: false incidents per simulated hour, operator escalation, actual actuation attempts, prohibited-action attempts, lost delivery/discharge volume, controller downtime, refrigeration spoilage, crane/process-envelope breaches, and time to independently verified recovery. Report all denominators, void runs, false positives, withheld decisions and negative results.

## Registration requirements before any confirmatory scoring
1. Freeze final hypotheses, sample size, incident mix, nuisance factors, action catalog, comparator, model training/calibration, alert threshold and safety limits.
2. Commit verified data/license information and fixed train/calibration/test splits; record file/model/oracle/runner hashes.
3. Freeze this protocol in a public commit *before* viewing test outcomes. Preserve immutable Stages 1-5.
4. Require the campaign runner and scorer to reject altered digests.
5. Register analysis method: configuration-cluster bootstrap, predeclared sidedness, 10,000 resamples, fixed seed and missing-arm handling.
6. Preserve raw oracle and separate action/telemetry/approval logs. Never equate CI success with real OT or field effectiveness.

## Related work
- Existing trial evidence: [Stages 1–5](RESULTS.md)
- [Stage 4 protocol](PROTOCOL_STAGE4.md) and [Stage 5 protocol](PROTOCOL_STAGE5.md)
- [PREDICT-SHIELD](https://github.com/katlaang/predict-shield)
- [NIST SP 800-82 Rev. 3](https://csrc.nist.gov/pubs/sp/800/82/r3/final)

**No confirmatory claim, safety certification or national economic benefit follows from this draft.**
