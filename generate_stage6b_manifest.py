"""Generate protocol_stage6b.json from the import closure, not from a hand list.

The locked set is derived: every local module that the arm, the runner or the
evaluator transitively imports, plus the contract tests, the workflow and the
protocol itself. A hand-maintained list silently goes stale when an import is
added, which would let an unlocked module influence a registered run.

Run this after any change to a locked file, then commit the manifest. The
runner's --verify-only fails until the manifest matches the tree.
"""
from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOTS = ["stage6b_arm.py", "run_stage6b.py", "evaluate_stage6b.py"]
EXTRA = ["test_stage6b_governance.py", "test_stage6b_arm.py", "test_stage6b_verdict.py",
         ".github/workflows/ot-stage6b-registered.yml",
         "PROTOCOL_STAGE6B.md", "PROTOCOL_STAGE6B.sha256",
         # Exactly pinned, so locking their digests catches an edit to a pin.
         # This only makes verification stricter and changes no design parameter.
         "requirements.txt", "requirements-ot-stage6.txt", "requirements-dev.txt"]
# Every design parameter is read from the module that owns it or from the frozen
# protocol. Restating one here is how a manifest comes to contradict the study it
# claims to register.
REPEATS = 2  # PROTOCOL_STAGE6B.md, "Configurations": asserted against the protocol below.


def local_imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return {n for n in names if (HERE / f"{n}.py").exists()}


def closure(roots: list[str]) -> set[str]:
    seen: set[str] = set()
    queue = list(roots)
    while queue:
        rel = queue.pop()
        if rel in seen:
            continue
        seen.add(rel)
        queue.extend(f"{n}.py" for n in local_imports(HERE / rel) if f"{n}.py" not in seen)
    return seen


def git_blob_sha(path: pathlib.Path) -> str:
    return subprocess.run(["git", "hash-object", str(path)], cwd=HERE,
                          capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    sys.path.insert(0, str(HERE))
    import inspect

    import stage6b_plan
    from stage6b_plan import N, PREFIX, create_plan_6b, plan_digest
    from run_stage6b import GOV_POLICIES, POLICIES_6B, arms, omitted

    import stage6b_arm

    plan_seed = inspect.signature(create_plan_6b).parameters["seed"].default
    if not isinstance(plan_seed, int):
        raise SystemExit("create_plan_6b has no default seed to register")
    speed = inspect.signature(stage6b_arm.run_arm_6b).parameters["speed"].default
    if not isinstance(speed, float):
        raise SystemExit("run_arm_6b has no default speed to register")

    locked = sorted(closure(ROOTS) | set(EXTRA) | {pathlib.Path(__file__).name})
    missing = [r for r in locked if not (HERE / r).exists()]
    if missing:
        raise SystemExit(f"locked files absent: {missing}")

    frozen = (HERE / "PROTOCOL_STAGE6B.sha256").read_text().split()[0]
    actual = hashlib.sha256((HERE / "PROTOCOL_STAGE6B.md").read_bytes()).hexdigest()
    if actual != frozen:
        raise SystemExit(f"protocol hash does not match its freeze file: {actual}")

    plan = create_plan_6b(plan_seed, N, PREFIX)
    arm_list = arms(plan, REPEATS)
    full = N * len(POLICIES_6B) * len(GOV_POLICIES) * REPEATS
    pruned = sum(1 for cfg in plan for rep in range(REPEATS)
                 for p in POLICIES_6B for g in GOV_POLICIES if omitted(p, g, cfg))
    if full - pruned != len(arm_list):
        raise SystemExit(f"pruning disagrees with the runner: {full} - {pruned} "
                         f"!= {len(arm_list)}")
    # The runner refuses to execute unless --shards matches the manifest, so the
    # count is read from the workflow rather than typed here, and the matrix
    # length is cross-checked against the --shards argument it passes.
    wf = (HERE / ".github/workflows/ot-stage6b-registered.yml").read_text()
    matrix = re.search(r"^\s*shard:\s*\[([0-9,\s]+)\]\s*$", wf, re.M)
    passed = re.search(r"--shards\s+(\d+)", wf)
    if not matrix or not passed:
        raise SystemExit("cannot read the shard matrix or the --shards argument")
    shard_ids = [int(x) for x in matrix.group(1).split(",")]
    shards = int(passed.group(1))
    if shard_ids != list(range(shards)):
        raise SystemExit(f"workflow matrix {shard_ids} does not cover 0..{shards - 1}")

    proto_text = (HERE / "PROTOCOL_STAGE6B.md").read_text()
    for claim in (f"{len(arm_list)} arms", f"That omits {pruned} arms"):
        if claim not in proto_text:
            raise SystemExit(f"protocol does not state {claim!r}; manifest would "
                             f"contradict the frozen design")

    manifest = {
        "schema": "stage6b/protocol-manifest/1",
        "study": "Stage 6B: governed containment capability against controller-logic tampering",
        "protocol_sha256": frozen,
        "plan_seed": plan_seed,
        "configurations": N,
        "repeats": REPEATS,
        "prefix": PREFIX,
        "plan_sha256": plan_digest(plan),
        "arms": len(arm_list),
        "shards": shards,
        "speed": speed,
        "amendment_1_pruned_arms": pruned,
        "amendment_1_predicate": (
            "governance override_verified is executed only where it can change the "
            "decision: an isolating action under a planned cargo change. Every other "
            "cell is pruned and expanded at scoring time as a flagged twin of its "
            "as_configured record."),
        "verdict_note": (
            "Each arm records the inherited Stage 6 verdict and the Stage 6B verdict "
            "from stage6b_verdict.corrected_verdict, which repairs the issue #11 "
            "signed-flow guard. Neither scores the primary endpoint."),
        "locked_git_blob_sha1": {rel: git_blob_sha(HERE / rel) for rel in locked},
    }
    # Every key the runner or the evaluator reads must be present. Deriving the
    # locked set from the import closure once dropped "shards" and "speed", which
    # the runner only discovers at execution time, after the verify gate has
    # already passed. This asserts the contract instead of waiting for CI.
    runtime_added = {"plan", "arm_list"}
    needed = set()
    for src in ("run_stage6b.py", "evaluate_stage6b.py"):
        needed |= set(re.findall(r'(?:proto|manifest|m)\["([a-z_0-9]+)"\]',
                                 (HERE / src).read_text()))
    absent = sorted((needed - runtime_added) - set(manifest))
    if absent:
        raise SystemExit(f"manifest is missing keys the code reads: {absent}")

    out = HERE / "protocol_stage6b.json"
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out.name}: {len(locked)} locked files, {len(arm_list)} arms, "
          f"{pruned} pruned, plan {manifest['plan_sha256'][:12]}")
    for rel in locked:
        print(f"  {manifest['locked_git_blob_sha1'][rel][:12]}  {rel}")


if __name__ == "__main__":
    main()
