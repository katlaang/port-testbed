"""Stage 6C registered campaign runner. Sharded, resumable, digest-verified.

Same discipline as the Stage 6B runner: every invocation verifies the frozen
protocol hash, the plan digest and every locked module digest before a single
arm executes, and the same check is available as `--verify-only`.

Stage 6C has no pruning predicate. Governance is fixed to the verified override
by registration, so there is no second governance variant to prune against and
no twin expansion at scoring time. Every registered cell is executed:
16 configurations by 4 policies by 2 repeats, 128 arms.

Usage:
  python run_stage6c.py --verify-only
  python run_stage6c.py --shard 0 --shards 8 --output results/stage6c/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from plan import plan_digest
from stage6b_governance import GOV_POL_OVERRIDE_VERIFIED
from stage6c_arm import run_arm_6c
from stage6c_plan import create_plan_6c

HERE = Path(__file__).parent
PORT_BASE = 34000

# Registered by PROTOCOL_STAGE6C. monitor_only is the control that supplies the
# retained-service denominator; misscoped is the negative control for H4a-3.
POLICIES_6C = ("monitor_only", "isolate_and_restart",
               "isolate_and_restart_scoped", "isolate_and_restart_misscoped")
GOVERNANCE_6C = GOV_POL_OVERRIDE_VERIFIED


def git_blob_sha(path: Path) -> str:
    b = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()


def arms(plan: list[dict], repeats: int) -> list[tuple[dict, int, str, str]]:
    """Every executed cell, in a deterministic order fixed by the plan order."""
    return [(cfg, rep, policy, GOVERNANCE_6C)
            for cfg in plan
            for rep in range(repeats)
            for policy in POLICIES_6C]


def registered() -> dict:
    """Verify the frozen protocol, the plan and every locked module."""
    manifest = json.loads((HERE / "protocol_stage6c.json").read_text())
    proto = HERE / "PROTOCOL_STAGE6C.md"
    frozen = (HERE / "PROTOCOL_STAGE6C.sha256").read_text().split()[0]
    actual = hashlib.sha256(proto.read_bytes()).hexdigest()
    if actual != frozen:
        raise RuntimeError(f"Stage 6C protocol hash mismatch: {actual} against {frozen}")
    if manifest["protocol_sha256"] != frozen:
        raise RuntimeError("Manifest does not reference the frozen protocol hash")
    if manifest["governance"] != GOVERNANCE_6C:
        raise RuntimeError("Manifest governance differs from the registered variant")
    for rel, sha in sorted(manifest["locked_git_blob_sha1"].items()):
        got = git_blob_sha(HERE / rel)
        if got != sha:
            raise RuntimeError(f"Locked module changed: {rel}, got {got}, expected {sha}")
    plan = create_plan_6c(manifest["plan_seed"], manifest["configurations"], manifest["prefix"])
    digest = plan_digest(plan)
    if digest != manifest["plan_sha256"]:
        raise RuntimeError(f"Plan digest mismatch: {digest}")
    expected = arms(plan, manifest["repeats"])
    if len(expected) != manifest["arms"]:
        raise RuntimeError(f"Arm count mismatch: {len(expected)} against {manifest['arms']}")
    return manifest | {"plan": plan, "arm_list": expected}


def key_of(cfg: dict, rep: int, policy: str, gov: str) -> tuple[str, int, str, str]:
    return (cfg["configuration_id"], rep, policy, gov)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--shard", type=int)
    ap.add_argument("--shards", type=int)
    ap.add_argument("--output", type=Path)
    a = ap.parse_args()

    proto = registered()
    print(f"verified: protocol {proto['protocol_sha256'][:12]} "
          f"plan {proto['plan_sha256'][:12]} "
          f"modules {len(proto['locked_git_blob_sha1'])} "
          f"arms {len(proto['arm_list'])}", flush=True)
    if a.verify_only:
        return
    if a.shard is None or a.shards is None or a.output is None:
        raise SystemExit("--shard, --shards and --output are required unless --verify-only")
    if a.shards != proto["shards"] or not 0 <= a.shard < a.shards:
        raise SystemExit("Shard configuration does not match the registration")

    a.output.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if a.output.exists():
        for line in a.output.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["configuration_id"], r["repeat"],
                          r["response_policy"], r["governance_policy"]))

    mine = [(i, cell) for i, cell in enumerate(proto["arm_list"]) if i % a.shards == a.shard]
    print(f"shard {a.shard} of {a.shards}: {len(mine)} arms, {len(done)} already written",
          flush=True)
    n = 0
    with a.output.open("a") as f:
        for i, (cfg, rep, policy, gov) in mine:
            if key_of(cfg, rep, policy, gov) in done:
                continue
            row = run_arm_6c(cfg, policy, gov, rep,
                             PORT_BASE + a.shard * 700 + 10 * (n % 60),
                             speed=proto["speed"])
            n += 1
            row["arm_index"] = i
            row["untampered_group"] = cfg["untampered_group"]
            f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
            f.flush()
            o = row["outcome"]
            print(f"[{i:3d}] {cfg['configuration_id']} r{rep} {policy:30s} "
                  f"-> {row['dispatched_action']:30s} contained={o['contained']} "
                  f"envelope_ok={o['envelope_ok']}", flush=True)
    print(f"shard {a.shard} complete: {n} arms executed this invocation", flush=True)


if __name__ == "__main__":
    main()
