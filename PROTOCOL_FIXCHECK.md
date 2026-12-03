# Confirmation run: atomic crane I/O (registration 2)

Status: registration 2, made before confirmation run 2. Its SHA-256 is in `PROTOCOL_FIXCHECK.sha256`;
`protocol_fixcheck.json` records the plan digest and the SHA-256 of the runner's dependencies.

## Background

In stage 3, the consistency gate rejected 4 of 90 clean collections, all on the crane
motor-current check. A read-only diagnostic of the committed records (`diagnose_stage3.py`)
showed they were torn reads: the crane server wrote load, hoist speed and motor current as
separate node writes, and the collector read them as separate node reads, so a read during a
hoist start or stop could combine a new speed with the previous current.

## Fix (enabled by the configuration flag `crane_atomic_io`)

* The crane server writes all of a sample's node values with no yield between them, so no
  Read request can interleave with a sample.
* The collector reads every node of every crane in a single OPC UA Read service request.

A stress test (unit test `AtomicCraneIO`) publishes alternating hoisting and idle samples as fast
as possible while reading; with the fix no read combines values from different samples.

Stage 3's registered results are not changed. Stage 3 remains reproducible from its
registration commit 51e892e.

## Design

Re-run the monitor-only arm of every stage 3 test episode: plan seed 20261214, 30 configurations,
3 repeats (90 arms), fault placement seed 20261215, with `crane_atomic_io` enabled, collecting
every stage 3 condition through the real endpoints. The other four actions are not re-run, so no
policy outcome is re-scored.

## Prediction and report

Prediction: the consistency gate at k = 3 rejects none of the 90 clean collections. Reported:
gate outcomes for every condition and gate at k = 3, the tolerance sweep (k in 1, 2, 3, 4, 6),
and the number of direct-snapshot crane readings whose motor current differs from the current
model by more than 100 A. Every episode is reported; none is excluded.

## Run 1 and the defect it found

Run 1 (workflow run 46310511504, registered at commit f00c8b1, result in
`results/fixcheck-result.json`) rejected every collection under every condition. Its direct
snapshots read zeros: the atomic publish called the server's address-space write without
awaiting it, so the live crane server never updated, and the first stress test did not detect
this because zeros satisfied its check. Run 1's result stands as recorded. For registration 2
the publish awaits every write (which cannot yield without datachange subscriptions), the stress
test requires real non-zero samples of both kinds and exact agreement of each current with its
own speed, and the evaluation reports how many readings it checked and requires at least one.
Run 2's result is written to `results/fixcheck2-result.json`.
