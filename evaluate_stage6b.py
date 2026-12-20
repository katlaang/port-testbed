"""Stage 6B scorer. Merges shards, proves completeness, then scores H1 to H4b.

Completeness is asserted before any statistic is computed: every one of the
registered arms must be present exactly once, or the run is incomplete and
nothing is reported.

Pruned cells, the ones Amendment 1 omits because the override policy cannot
change their decision, are expanded as twins of their `as_configured`
counterpart so that full-factorial tables stay balanced without having executed
duplicate seeds. Twins are flagged, never silently merged.
"""
from __future__ import annotations

import argparse
import glob
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import random
from scipy.stats import beta, binomtest

from run_stage6b import omitted, registered
from stage6b_governance import GOV_POL_OVERRIDE_VERIFIED

H1_THRESHOLD = 0.80
MIN_DISCORDANT_FOR_BOOTSTRAP = 6
RESAMPLES = 10_000


def clopper_lower(k: int, n: int, alpha: float = 0.05) -> float:
    return float(beta.ppf(alpha / 2, k, n - k + 1)) if 0 < k <= n else (0.0 if n else float("nan"))


def load(paths: list[str]) -> list[dict]:
    rows = []
    for p in paths:
        for f in sorted(glob.glob(p)):
            for line in Path(f).read_text().splitlines():
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def completeness(rows: list[dict], proto: dict) -> dict:
    expected = {(c["configuration_id"], r, p, g) for c, r, p, g in proto["arm_list"]}
    seen = defaultdict(int)
    for row in rows:
        seen[(row["configuration_id"], row["repeat"],
              row["response_policy"], row["governance_policy"])] += 1
    missing = sorted(expected - set(seen))
    duplicated = sorted(k for k, v in seen.items() if v > 1)
    unexpected = sorted(set(seen) - expected)
    return {"expected": len(expected), "present": len(seen), "missing": missing,
            "duplicated": duplicated, "unexpected": unexpected,
            "complete": not (missing or duplicated or unexpected)}


def with_twins(rows: list[dict], proto: dict) -> list[dict]:
    """Expand the omitted cells as flagged twins of their as_configured record."""
    base = {(r["configuration_id"], r["repeat"], r["response_policy"]): r
            for r in rows if r["governance_policy"] == "as_configured"}
    out = list(rows)
    for cfg in proto["plan"]:
        for rep in range(proto["repeats"]):
            for policy in {r["response_policy"] for r in rows}:
                if not omitted(policy, GOV_POL_OVERRIDE_VERIFIED, cfg):
                    continue
                src = base.get((cfg["configuration_id"], rep, policy))
                if src is None:
                    continue
                twin = dict(src)
                twin["governance_policy"] = GOV_POL_OVERRIDE_VERIFIED
                twin["twin_of_as_configured"] = True
                out.append(twin)
    return out


def by_config(rows: list[dict], policy: str, field, governance="as_configured") -> dict:
    """Mean of `field` per configuration for one policy. Configurations are the
    inference unit; repeats are paired measurements inside one."""
    acc = defaultdict(list)
    for r in rows:
        if r["response_policy"] == policy and r["governance_policy"] == governance:
            acc[r["configuration_id"]].append(float(bool(field(r))))
    return {k: mean(v) for k, v in acc.items()}


def paired(rows: list[dict], a: str, b: str, field, governance="as_configured",
           only=None) -> dict:
    """Configuration-clustered comparison of policy a against policy b."""
    pa, pb = by_config(rows, a, field, governance), by_config(rows, b, field, governance)
    keys = sorted(set(pa) & set(pb) & (set(only) if only is not None else set(pa)))
    diffs = [pa[k] - pb[k] for k in keys]
    nz = [d for d in diffs if d != 0]
    out = {"a": a, "b": b, "configurations": len(keys), "discordant": len(nz),
           "mean_difference": mean(diffs) if diffs else float("nan"),
           "a_rate": mean(pa[k] for k in keys) if keys else float("nan"),
           "b_rate": mean(pb[k] for k in keys) if keys else float("nan")}
    wins = sum(1 for d in nz if d > 0)
    out["sign_test_p"] = binomtest(wins, len(nz), 0.5).pvalue if nz else float("nan")
    if len(nz) >= MIN_DISCORDANT_FOR_BOOTSTRAP:
        rng = random.Random(60211)
        n = len(diffs)
        s = sorted(mean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(RESAMPLES))
        out["cluster_ci95"] = [s[int(.025 * RESAMPLES)], s[min(RESAMPLES - 1, int(.975 * RESAMPLES))]]
    else:
        out["cluster_ci95"] = None
        out["ci_withheld_reason"] = (
            f"only {len(nz)} discordant configurations; a one-sided discordance pattern "
            f"makes the percentile bootstrap anti-conservative below "
            f"{MIN_DISCORDANT_FOR_BOOTSTRAP}")
    return out


def score(rows: list[dict], proto: dict) -> dict:
    contained = lambda r: r["outcome"]["contained"]          # noqa: E731
    clean = lambda r: r["outcome"]["contained"] and r["outcome"]["envelope_ok"]   # noqa: E731
    breach = lambda r: not r["outcome"]["envelope_ok"]       # noqa: E731
    authorised = [r for r in rows if r["dispatched_action"] == r["response_policy"]]
    persistent = {c["configuration_id"] for c in proto["plan"] if c["persistent"]}
    non_persistent = {c["configuration_id"] for c in proto["plan"] if not c["persistent"]}

    ir = [r for r in authorised if r["response_policy"] == "isolate_and_restart"]
    k = sum(1 for r in ir if contained(r))
    h1 = {"authorised_attempts": len(ir), "contained": k,
          "rate": k / len(ir) if ir else float("nan"),
          "exact_lower_95": clopper_lower(k, len(ir)) if ir else float("nan"),
          "threshold": H1_THRESHOLD}
    h1["supported"] = bool(ir) and h1["exact_lower_95"] >= H1_THRESHOLD

    res = {
        "primary_endpoint": "contained and envelope intact, independently witnessed",
        "H1": h1,
        "H2_reload_necessary": paired(rows, "isolate_and_restart", "isolate_and_restore", contained),
        "H3_block_necessary_persistent": paired(rows, "isolate_and_restart", "restart_controller",
                                                contained, only=persistent),
        "H3_positive_control_non_persistent": paired(rows, "restart_controller", "monitor_only",
                                                     contained, only=non_persistent),
        "H4a_scoped_contains": paired(rows, "isolate_and_restart_scoped", "isolate_and_restart",
                                      contained),
        "H4a_scoped_breaches_less": paired(rows, "isolate_and_restart", "isolate_and_restart_scoped",
                                           breach),
        "H4b_misscoped_costs": paired(rows, "isolate_and_restart", "isolate_and_restart_misscoped",
                                      contained),
    }
    res["H2_reload_necessary"]["supported"] = (
        res["H2_reload_necessary"]["mean_difference"] > 0
        and res["H2_reload_necessary"]["sign_test_p"] < 0.05)
    res["H3_block_necessary_persistent"]["supported"] = (
        res["H3_block_necessary_persistent"]["mean_difference"] > 0
        and res["H3_block_necessary_persistent"]["sign_test_p"] < 0.05)
    res["H4a_supported"] = bool(
        res["H4a_scoped_contains"]["mean_difference"] >= 0
        and res["H4a_scoped_breaches_less"]["mean_difference"] > 0
        and res["H4a_scoped_breaches_less"]["sign_test_p"] < 0.05)
    res["H4b_misscoped_costs"]["supported"] = (
        res["H4b_misscoped_costs"]["mean_difference"] > 0
        and res["H4b_misscoped_costs"]["sign_test_p"] < 0.05)

    res["primary_rate_by_policy"] = {
        p: {"authorised": sum(1 for r in authorised if r["response_policy"] == p),
            "clean": sum(1 for r in authorised if r["response_policy"] == p and clean(r))}
        for p in sorted({r["response_policy"] for r in rows})}
    res["governance"] = {
        "refusals": sorted({(r["configuration_id"], r["response_policy"])
                            for r in rows
                            if r["governed_action"]["decision"]["code"] == "PLANNED_MAINTENANCE_CONFLICT"}),
        "overrides_applied": sum(1 for r in rows if r["governed_action"].get("overrides_applied")),
    }
    res["cargo"] = {
        lvl: {"scheduled": sum(1 for r in rows if r["cargo_level"] == lvl and r["cargo"]["scheduled"]),
              "completed": sum(1 for r in rows if r["cargo_level"] == lvl and r["cargo"]["completed"]),
              "out_of_band_min": round(sum(r["cargo"]["out_of_band_min"] or 0.0
                                           for r in rows if r["cargo_level"] == lvl), 1)}
        for lvl in ("none", "pending", "completed")}
    # Descriptive only. The primary endpoint is scored from the oracle's
    # contained and envelope_ok under witness scope, never from a verdict.
    # This quantifies how far the inherited issue #11 sign defect reaches: any
    # arm where the two disagree is one the Stage 6 verdict would have abstained
    # on because the response produced a flow surplus.
    disagree = [r for r in rows if not r.get("verdicts_agree", True)]
    res["verdict_audit"] = {
        "arms": len(rows),
        "agree": sum(1 for r in rows if r.get("verdicts_agree", True)),
        "disagree": len(disagree),
        "stage6_abstained_where_stage6b_verified": sum(
            1 for r in disagree if r["verdict_status"] == "INDETERMINATE"
            and r["stage6b_verdict_status"] == "VERIFIED"),
        "stage6b_verified": sum(1 for r in rows
                                if r.get("stage6b_verdict_status") == "VERIFIED"),
        "stage6_verified": sum(1 for r in rows if r["verdict_status"] == "VERIFIED"),
    }
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    a = ap.parse_args()
    proto = registered()
    rows = load(a.inputs)
    comp = completeness(rows, proto)
    print(json.dumps({"completeness": comp}, indent=2))
    if not comp["complete"]:
        raise SystemExit("Incomplete campaign: refusing to compute statistics")
    print(json.dumps({"status": "REGISTERED_STAGE6B",
                      "protocol_sha256": proto["protocol_sha256"],
                      "plan_sha256": proto["plan_sha256"],
                      **score(with_twins(rows, proto), proto)}, indent=2, default=str))


if __name__ == "__main__":
    main()
