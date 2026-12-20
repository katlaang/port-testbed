"""Stage 6B registered campaign runner. Sharded, resumable, digest-verified.

Every invocation verifies the frozen protocol hash, the plan digest and the
locked module digests before a single arm executes, so a run cannot proceed
against code that differs from the manifest. The same check is available as
`--verify-only` for the workflow's first step.

Usage:
  python run_stage6b.py --verify-only
  python run_stage6b.py --shard 0 --shards 8 --output results/stage6b/shard-0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from stage6b_arm import POLICIES_6B, run_arm_6b
from stage6b_governance import GOV_POL_OVERRIDE_VERIFIED, ISOLATING, POLICIES as GOV_POLICIES
from stage6b_plan import create_plan_6b
from plan import plan_digest

HERE = Path(__file__).parent
PORT_BASE = 30000


def git_blob_sha(path: Path) -> str:
    b = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()


def omitted(response_policy: str, governance: str, cfg: dict) -> bool:
    """PROTOCOL_STAGE6B amendment 1, stated as code.

    A cell is omitted if and only if the override policy cannot change its
    decision: the response policy does not isolate, or the configuration carries
    no cargo change for the override to be invoked over.
    """
    return governance == GOV_POL_OVERRIDE_VERIFIED and (
        response_policy not in ISOLATING or cfg["cargo_level"] == "none")


def arms(plan: list[dict], repeats: int) -> list[tuple[dict, int, str, str]]:
    """Every executed cell, in a deterministic order fixed by the plan order."""
    out = []
    for cfg in plan:
        for rep in range(repeats):
            for policy in POLICIES_6B:
                for gov in GOV_POLICIES:
                    if not omitted(policy, gov, cfg):
                        out.append((cfg, rep, policy, gov))
    return out


def registered() -> dict:
    """Verify the frozen protocol, the plan and every locked module."""
    manifest = json.loads((HERE / "protocol_stage6b.json").read_text())
    proto = HERE / "PROTOCOL_STAGE6B.md"
    frozen = (HERE / "PROTOCOL_STAGE6B.sha256").read_text().split()[0]
    actual = hashlib.sha256(proto.read_bytes()).hexdigest()
    if actual != frozen:
        raise RuntimeError(f"Stage 6B protocol hash mismatch: {actual} against {frozen}")
    if manifest["protocol_sha256"] != frozen:
        raise RuntimeError("Manifest does not reference the frozen protocol hash")
    for rel, sha in sorted(manifest["locked_git_blob_sha1"].items()):
        got = git_blob_sha(HERE / rel)
        if got != sha:
            raise RuntimeError(f"Locked module changed: {rel}, got {got}, expected {sha}")
    plan = create_plan_6b(manifest["plan_seed"], manifest["configurations"], manifest["prefix"])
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
    print(f"shard {a.shard} of {a.shards}: {len(mine)} arms, {len(done)} already written", flush=True)
    n = 0
    with a.output.open("a") as f:
        for i, (cfg, rep, policy, gov) in mine:
            if key_of(cfg, rep, policy, gov) in done:
                continue
            row = run_arm_6b(cfg, policy, gov, rep,
                             PORT_BASE + a.shard * 700 + 10 * (n % 60),
                             speed=proto["speed"])
            n += 1
            row["arm_index"] = i
            f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
            f.flush()
            o = row["outcome"]
            print(f"[{i:3d}] {cfg['configuration_id']} r{rep} {policy:30s} {gov:24s} "
                  f"-> {row['dispatched_action']:30s} contained={o['contained']} "
                  f"envelope_ok={o['envelope_ok']}", flush=True)
    print(f"shard {a.shard} complete: {n} arms executed this invocation", flush=True)


if __name__ == "__main__":
    main()
