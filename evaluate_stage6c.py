"""Stage 6C scorer: retained service on the untampered group.

Completeness is asserted before any statistic is computed. Every registered arm
must be present exactly once or nothing is scored, because a partial campaign
scored as if whole is worse than no result.

The primary endpoint is PROTOCOL_STAGE6C's retained-service fraction: the
untampered group's output in a policy arm divided by the same group's output in
the matched `monitor_only` arm on the same configuration and repeat. Output is
absolute and taken from the oracle, not reconstructed:

  untampered group "tanks"  -> oracle discharged + delivered, cubic metres
  untampered group "cranes" -> crane lifts

The protocol defines the endpoint on output rather than on a rate, so that is
what is computed here. Observation-window lengths are reported alongside as a
diagnostic, because the ratio is only clean where the matched arms observed for
comparable spans; a systematic difference is a limitation to disclose rather
than something to normalise away after the fact.

Denominators are guarded as registered: a configuration whose control output is
not strictly positive is excluded and reported with its denominator, and if more
than four of the 16 are excluded the primary endpoint is reported as not
estimable.

Usage:
  python evaluate_stage6c.py 'results/stage6c/shard-*.jsonl' --out results/stage6c-result.json
"""
from __future__ import annotations

import argparse
import glob
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

from scipy.stats import beta, binomtest

from run_stage6c import GOVERNANCE_6C, POLICIES_6C, arms, registered

RESAMPLES = 10_000
MIN_DISCORDANT_FOR_BOOTSTRAP = 6
MAX_EXCLUDED_CONFIGURATIONS = 4
NON_INFERIORITY_MARGIN = 1 / 16  # PROTOCOL_STAGE6C, one configuration's worth
CONTROL = "monitor_only"


def clopper_lower(k: int, n: int, alpha: float = 0.05) -> float:
    return float(beta.ppf(alpha / 2, k, n - k + 1)) if 0 < k <= n else (0.0 if n else None)


def load(paths: list[str]) -> list[dict]:
    rows = []
    for pattern in paths:
        for path in sorted(glob.glob(pattern)):
            for line in Path(path).read_text().splitlines():
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def completeness(rows: list[dict], proto: dict) -> dict:
    want = {(cfg["configuration_id"], rep, pol, gov)
            for cfg, rep, pol, gov in arms(proto["plan"], proto["repeats"])}
    seen = defaultdict(int)
    for r in rows:
        seen[(r["configuration_id"], r["repeat"],
              r["response_policy"], r["governance_policy"])] += 1
    missing = sorted(want - set(seen))
    dupes = sorted(k for k, n in seen.items() if n > 1)
    extra = sorted(set(seen) - want)
    return {"expected": len(want), "present": len(seen),
            "missing": [list(k) for k in missing],
            "duplicated": [list(k) for k in dupes],
            "unexpected": [list(k) for k in extra],
            "complete": not missing and not dupes and not extra}


def untampered_output(row: dict) -> float:
    """Absolute output of the group that was not tampered with."""
    group = row["untampered_group"]
    if group == "tanks":
        t = row["oracle_truth"]
        return float(t["discharged"]) + float(t["delivered"])
    if group == "cranes":
        return float(row["outcome"]["crane_lifts"])
    raise ValueError(f"Unknown untampered group {group!r}")


def retained(rows: list[dict]) -> tuple[dict, dict, list]:
    """Retained-service fraction per (configuration, repeat, policy).

    Returns the fractions, the control denominators, and the excluded
    configurations with the denominator that disqualified them.
    """
    control = {}
    for r in rows:
        if r["response_policy"] == CONTROL:
            control[(r["configuration_id"], r["repeat"])] = untampered_output(r)
    excluded = sorted({cid for (cid, _), v in control.items() if not v > 0})
    frac: dict = {}
    for r in rows:
        if r["response_policy"] == CONTROL:
            continue
        key = (r["configuration_id"], r["repeat"])
        denom = control.get(key)
        if denom is None or not denom > 0:
            continue
        frac[(r["configuration_id"], r["repeat"], r["response_policy"])] = (
            untampered_output(r) / denom)
    detail = [{"configuration_id": cid,
               "control_denominators": [control[k] for k in sorted(control) if k[0] == cid]}
              for cid in excluded]
    return frac, control, detail


def by_config(frac: dict, policy: str) -> dict:
    acc = defaultdict(list)
    for (cid, _rep, pol), v in frac.items():
        if pol == policy:
            acc[cid].append(v)
    return {k: mean(v) for k, v in acc.items()}


def paired_numeric(pa: dict, pb: dict, a: str, b: str) -> dict:
    keys = sorted(set(pa) & set(pb))
    diffs = [pa[k] - pb[k] for k in keys]
    nz = [d for d in diffs if d != 0]
    out = {"a": a, "b": b, "configurations": len(keys), "discordant": len(nz),
           "mean_difference": float(mean(diffs)) if diffs else None,
           "a_mean": float(mean(pa[k] for k in keys)) if keys else None,
           "b_mean": float(mean(pb[k] for k in keys)) if keys else None}
    wins = sum(1 for d in nz if d > 0)
    out["sign_test_p"] = float(binomtest(wins, len(nz), 0.5).pvalue) if nz else None
    if len(nz) >= MIN_DISCORDANT_FOR_BOOTSTRAP:
        rng = random.Random(60311)
        n = len(diffs)
        s = sorted(mean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(RESAMPLES))
        out["cluster_ci95"] = [s[int(.025 * RESAMPLES)],
                               s[min(RESAMPLES - 1, int(.975 * RESAMPLES))]]
    else:
        out["cluster_ci95"] = None
        out["ci_withheld_reason"] = ("no discordant configurations (empty comparison)"
            if not nz else
            f"only {len(nz)} discordant configurations; a one-sided discordance pattern "
            f"makes the percentile bootstrap anti-conservative below "
            f"{MIN_DISCORDANT_FOR_BOOTSTRAP}")
    return out


def contained_by_config(rows: list[dict], policy: str) -> dict:
    acc = defaultdict(list)
    for r in rows:
        if r["response_policy"] == policy:
            o = r["outcome"]
            acc[r["configuration_id"]].append(float(bool(o["contained"] and o["envelope_ok"])))
    return {k: mean(v) for k, v in acc.items()}


def _unit_mean(rows: list[dict], policy: str, group: str) -> float | None:
    """Mean absolute output for one policy within one untampered group.

    Cubic metres when the untampered group is the tanks, lifts when it is the
    cranes. Reported separately because the two cannot share a mean.
    """
    vals = [untampered_output(r) for r in rows
            if r["response_policy"] == policy and r["untampered_group"] == group]
    return round(float(mean(vals)), 2) if vals else None


def _frac_mean(frac: dict, rows: list[dict], policy: str, group: str) -> float | None:
    groups = {r["configuration_id"]: r["untampered_group"] for r in rows}
    vals = [v for (cid, _rep, pol), v in frac.items()
            if pol == policy and groups.get(cid) == group]
    return round(float(mean(vals)), 6) if vals else None


def score(rows: list[dict], proto: dict) -> dict:
    frac, control, excluded = retained(rows)
    res = {
        "status": "REGISTERED_STAGE6C",
        "protocol_sha256": proto["protocol_sha256"],
        "plan_sha256": proto["plan_sha256"],
        "governance": GOVERNANCE_6C,
        "primary_endpoint": ("retained-service fraction on the untampered group, "
                             "against the matched monitor_only arm"),
        "excluded_configurations": excluded,
        "primary_estimable": len(excluded) <= MAX_EXCLUDED_CONFIGURATIONS,
    }

    scoped = by_config(frac, "isolate_and_restart_scoped")
    unscoped = by_config(frac, "isolate_and_restart")
    misscoped = by_config(frac, "isolate_and_restart_misscoped")

    h1 = paired_numeric(scoped, unscoped, "isolate_and_restart_scoped", "isolate_and_restart")
    h1["supported"] = bool(res["primary_estimable"]
                           and h1["mean_difference"] is not None
                           and h1["sign_test_p"] is not None
                           and h1["mean_difference"] > 0 and h1["sign_test_p"] < 0.05)
    res["H4a_1_scoping_spares_untampered_group"] = h1

    # Non-inferiority: scoped containment must not fall below unscoped by more
    # than the registered margin. Registered as non-inferiority because Stage 6B
    # already indicates these are equal.
    cs, cu = contained_by_config(rows, "isolate_and_restart_scoped"), \
        contained_by_config(rows, "isolate_and_restart")
    keys = sorted(set(cs) & set(cu))
    delta = float(mean(cs[k] - cu[k] for k in keys)) if keys else None
    res["H4a_2_containment_non_inferior"] = {
        "a": "isolate_and_restart_scoped", "b": "isolate_and_restart",
        "configurations": len(keys),
        "scoped_clean_rate": float(mean(cs[k] for k in keys)) if keys else None,
        "unscoped_clean_rate": float(mean(cu[k] for k in keys)) if keys else None,
        "mean_difference": delta,
        "non_inferiority_margin": -NON_INFERIORITY_MARGIN,
        "supported": bool(delta is not None and delta >= -NON_INFERIORITY_MARGIN),
    }

    h3 = paired_numeric(scoped, misscoped, "isolate_and_restart_scoped",
                        "isolate_and_restart_misscoped")
    h3["supported"] = bool(res["primary_estimable"]
                           and h3["mean_difference"] is not None
                           and h3["sign_test_p"] is not None
                           and h3["mean_difference"] > 0 and h3["sign_test_p"] < 0.05)
    res["H4a_3_benefit_requires_correct_scope"] = h3

    # Descriptive, not hypotheses. Stage 6B gives direct reason to expect these
    # flat, and registering a flat measure as a hypothesis manufactures a null.
    res["descriptive"] = {
        policy: {
            "arms": sum(1 for r in rows if r["response_policy"] == policy),
            "clean": sum(1 for r in rows if r["response_policy"] == policy
                         and r["outcome"]["contained"] and r["outcome"]["envelope_ok"]),
            "contained": sum(1 for r in rows if r["response_policy"] == policy
                             and r["outcome"]["contained"]),
            "spoiled_units": sum(len(r["outcome"]["spoiled"]) for r in rows
                                 if r["response_policy"] == policy),
            "reefer_out_of_band_min": round(sum(r["outcome"]["reefer_out_of_band_min"] or 0.0
                                                for r in rows
                                                if r["response_policy"] == policy), 1),
            "overload_lifts": sum(r["outcome"]["overload_lifts"] for r in rows
                                  if r["response_policy"] == policy),
            # Split by unit. A single mean over both groups would average cubic
            # metres against lifts, which is not a physical quantity.
            "untampered_tank_m3": _unit_mean(rows, policy, "tanks"),
            "untampered_crane_lifts": _unit_mean(rows, policy, "cranes"),
            "arms_by_untampered_group": {
                g: sum(1 for r in rows if r["response_policy"] == policy
                       and r["untampered_group"] == g)
                for g in ("tanks", "cranes")},
        }
        for policy in sorted({r["response_policy"] for r in rows})}

    # Retained fraction split the same way, which is where the endpoint lives.
    res["retained_fraction_by_group"] = {
        policy: {g: _frac_mean(frac, rows, policy, g) for g in ("tanks", "cranes")}
        for policy in sorted({r["response_policy"] for r in rows}) if policy != CONTROL}

    # Diagnostic for the ratio's assumption that matched arms observed for
    # comparable spans. A systematic difference is disclosed, not corrected.
    spans = defaultdict(dict)
    for r in rows:
        spans[(r["configuration_id"], r["repeat"])][r["response_policy"]] = \
            float(r["oracle_truth"]["t"])
    ratios = [s[p] / s[CONTROL] for s in spans.values()
              for p in s if p != CONTROL and s.get(CONTROL)]
    res["observation_window_diagnostic"] = {
        "policy_over_control_span_ratio_mean": round(float(mean(ratios)), 4) if ratios else None,
        "min": round(min(ratios), 4) if ratios else None,
        "max": round(max(ratios), 4) if ratios else None,
        "note": ("the primary endpoint is defined on output, so a span ratio far from "
                 "1.0 would confound it and must be reported as a limitation"),
    }

    res["verdict_audit"] = {
        "arms": len(rows),
        "agree": sum(1 for r in rows if r.get("verdicts_agree", True)),
        "disagree": sum(1 for r in rows if not r.get("verdicts_agree", True)),
        "stage6b_verified": sum(1 for r in rows
                                if r.get("stage6b_verdict_status") == "VERIFIED"),
        "stage6_verified": sum(1 for r in rows if r["verdict_status"] == "VERIFIED"),
    }
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    proto = registered()
    rows = load(a.inputs)
    comp = completeness(rows, proto)
    print(json.dumps({"completeness": comp}, indent=2))
    if not comp["complete"]:
        raise SystemExit("Refusing to score an incomplete or duplicated campaign")

    res = {"completeness": comp} | score(rows, proto)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
