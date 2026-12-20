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


def by_config(rows: list[dict], policy: str, field, governance="as_configured",
              binary: bool = True) -> dict:
    """Mean of `field` per configuration for one policy. Configurations are the
    inference unit; repeats are paired measurements inside one.

    binary=True coerces through bool, which is right for the registered
    endpoints and is the default so their numbers are unchanged. A continuous
    outcome such as service loss must pass binary=False: under the coercion
    every nonzero value becomes 1.0, so two policies differing by hundreds of
    cubic metres compare as identical and the test reports a clean null.
    """
    acc = defaultdict(list)
    for r in rows:
        if r["response_policy"] == policy and r["governance_policy"] == governance:
            v = field(r)
            acc[r["configuration_id"]].append(float(bool(v)) if binary else float(v))
    return {k: mean(v) for k, v in acc.items()}


def paired(rows: list[dict], a: str, b: str, field, governance="as_configured",
           only=None, binary: bool = True) -> dict:
    """Configuration-clustered comparison of policy a against policy b."""
    pa = by_config(rows, a, field, governance, binary)
    pb = by_config(rows, b, field, governance, binary)
    keys = sorted(set(pa) & set(pb) & (set(only) if only is not None else set(pa)))
    diffs = [pa[k] - pb[k] for k in keys]
    nz = [d for d in diffs if d != 0]
    out = {"a": a, "b": b, "configurations": len(keys), "discordant": len(nz),
           "mean_difference": float(mean(diffs)) if diffs else None,
           "a_rate": float(mean(pa[k] for k in keys)) if keys else None,
           "b_rate": float(mean(pb[k] for k in keys)) if keys else None}
    wins = sum(1 for d in nz if d > 0)
    # None rather than NaN: NaN is not valid JSON and a consumer that parses it
    # leniently gets a value that silently fails every comparison.
    out["sign_test_p"] = float(binomtest(wins, len(nz), 0.5).pvalue) if nz else None
    if len(nz) >= MIN_DISCORDANT_FOR_BOOTSTRAP:
        rng = random.Random(60211)
        n = len(diffs)
        s = sorted(mean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(RESAMPLES))
        out["cluster_ci95"] = [s[int(.025 * RESAMPLES)], s[min(RESAMPLES - 1, int(.975 * RESAMPLES))]]
    else:
        out["cluster_ci95"] = None
        out["ci_withheld_reason"] = ("no discordant configurations (empty comparison)"
            if not nz else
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
    def mark(block: dict, *, minimum: float = 0.0) -> None:
        d, p = block["mean_difference"], block["sign_test_p"]
        block["supported"] = bool(d is not None and p is not None
                                  and d > minimum and p < 0.05)

    mark(res["H2_reload_necessary"])
    mark(res["H3_block_necessary_persistent"])
    mark(res["H4b_misscoped_costs"])
    # H4a needs both halves, so its verdict is nested in the block that carries
    # the decisive test rather than sitting loose at the top level.
    mark(res["H4a_scoped_breaches_less"])
    contains_ok = res["H4a_scoped_contains"]["mean_difference"]
    res["H4a_scoped_breaches_less"]["supported"] = bool(
        res["H4a_scoped_breaches_less"]["supported"]
        and contains_ok is not None and contains_ok >= 0)
    res["H4a_scoped_contains"]["supported"] = res["H4a_scoped_breaches_less"]["supported"]
    res["H4a_scoped_contains"]["verdict_note"] = (
        "H4a requires containment not to regress and breaches to fall; the decisive "
        "test is H4a_scoped_breaches_less and both blocks carry the same verdict")

    # Exploratory, decided after seeing the registered result. Recorded as such.
    #
    # Registered H4a is uninterpretable for two independent reasons. Under
    # as_configured the gate refuses an isolating action during a planned cargo
    # change, so the scoped action executes only on the 8 configurations whose
    # cargo_level is "none", where there is no collateral on the untampered side
    # to spare. And the primary endpoint is containment with the envelope intact,
    # which scoping does not change: its benefit is service continuity on the
    # group that was never tampered with, which that endpoint cannot see.
    #
    # This block therefore uses the override stratum, the 16 cargo-carrying
    # configurations, and differenced service loss as the outcome. It is not a
    # confirmatory test of H4a and must not be reported as one.
    cargo_cfgs = {c["configuration_id"] for c in proto["plan"]
                  if c["cargo_level"] in ("pending", "completed")}
    service_loss = lambda r: (r["outcome"]["lost_discharge_m3"]      # noqa: E731
                              + r["outcome"]["lost_delivery_m3"])
    exploratory = paired(rows, "isolate_and_restart", "isolate_and_restart_scoped",
                         service_loss, governance=GOV_POL_OVERRIDE_VERIFIED,
                         only=cargo_cfgs, binary=False)
    mark(exploratory)
    exploratory |= {
        "label": "exploratory_post_hoc",
        "outcome": "service loss on the untampered group, m3 (lost_discharge + lost_delivery)",
        "stratum": "cargo-carrying configurations under GOV-POL-OVERRIDE-VERIFIED",
        "registered": False,
        "why": ("registered H4a was scored under as_configured, where the gate's cargo "
                "refusal restricts the scoped action to the 8 cargo_level=none "
                "configurations, and on an endpoint that cannot see a service-continuity "
                "benefit; stratum and outcome were both chosen after seeing that result"),
        "confirmatory_requirement": ("a confirmatory claim needs a fresh registration with "
                                     "this outcome and stratum stated in advance and new seeds"),
    }
    res["H4a_exploratory_service_loss_override"] = exploratory

    # Two denominators. "expanded" counts the full-factorial table including the
    # 160 Amendment 1 twins; "executed_only" counts arms actually run, so a
    # reviewer can check raw trial counts without subtracting the twins by hand.
    def rate_table(src: list[dict]) -> dict:
        auth = [r for r in src if r["dispatched_action"] == r["response_policy"]]
        return {p: {"authorised": sum(1 for r in auth if r["response_policy"] == p),
                    "clean": sum(1 for r in auth if r["response_policy"] == p and clean(r))}
                for p in sorted({r["response_policy"] for r in src})}

    executed = [r for r in rows if not r.get("twin_of_as_configured")]
    res["primary_rate_by_policy"] = rate_table(rows)
    res["primary_rate_by_policy_denominators"] = {
        "expanded_rows": len(rows), "executed_rows": len(executed),
        "note": ("primary_rate_by_policy uses the expanded table; "
                 "primary_rate_by_policy_executed_only uses executed arms only")}
    res["primary_rate_by_policy_executed_only"] = rate_table(executed)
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
