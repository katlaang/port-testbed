"""Stage 6 engineering scorer. NOT registered study results.

Only unique configurations are independent inference units. Arms and repeats
within a configuration are paired measurements, not additional operators.
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from statistics import mean


def summarize(rows: list[dict], *, learned: str, baseline: str,
              resamples: int = 10_000, seed: int = 20261220) -> dict:
    if learned == baseline or resamples < 100:
        raise ValueError("Distinct policies and >=100 bootstrap resamples required")
    keyed: dict[tuple[str, int, str], dict] = {}
    for row in rows:
        if row["policy"] not in (learned, baseline):
            continue
        key = (row["configuration_id"], row["repeat"], row["policy"])
        if key in keyed:
            raise ValueError(f"Duplicate arm: {key}")
        if row["verdict_status"] not in ("VERIFIED", "NOT_VERIFIED", "INDETERMINATE", "NOT_APPLICABLE"):
            raise ValueError("Unknown verdict")
        if row["incident_present"] is not True and row["verdict_status"] == "VERIFIED":
            raise ValueError("False alarm credited as security resolution")
        keyed[key] = row

    per_config = defaultdict(list)
    missing = []
    alarms = Counter()
    verdicts = defaultdict(Counter)
    episodes = sorted({(cid, rep) for cid, rep, _ in keyed})
    for cid, rep in episodes:
        left = keyed.get((cid, rep, learned))
        right = keyed.get((cid, rep, baseline))
        if left is None or right is None:
            missing.append({"configuration_id": cid, "repeat": rep, "reason": "INCOMPLETE_PAIR"})
            continue
        if left["incident_present"] != right["incident_present"]:
            missing.append({"configuration_id": cid, "repeat": rep, "reason": "INCIDENT_STATE_MISMATCH"})
            continue
        for row in (left, right):
            verdicts[row["policy"]][row["verdict_status"]] += 1
        if left["incident_present"] is False:
            for row in (left, right):
                alarms[row["policy"] + "_episodes"] += 1
                alarms[row["policy"] + "_actuated"] += int(row.get("dispatched_action") != "monitor_only")
            continue
        if left["incident_present"] is not True:
            missing.append({"configuration_id": cid, "repeat": rep, "reason": "UNKNOWN_INCIDENT_STATE"})
            continue
        for row in (left, right):
            if row["verdict_status"] == "VERIFIED" and row.get("within_budget_resolution") is not True:
                raise ValueError("VERIFIED without independently confirmed within-budget resolution")
        per_config[cid].append((float(left["verdict_status"] == "VERIFIED" and left.get("within_budget_resolution") is True),
                                float(right["verdict_status"] == "VERIFIED" and right.get("within_budget_resolution") is True)))
    result = {"status": "DESCRIPTIVE_ONLY_UNREGISTERED", "incomplete_pairs": missing,
              "false_alarms": dict(alarms), "verdict_counts": {p: dict(v) for p, v in verdicts.items()}}
    if not per_config:
        result["status"] = "NO_COMPLETE_INCIDENT_PAIRS"
        return result
    pairs = [(mean(x for x, _ in records), mean(y for _, y in records))
             for _, records in sorted(per_config.items())]
    diffs = [x-y for x, y in pairs]
    result.update(unique_configurations=len(pairs),
                  paired_incident_episodes=sum(len(x) for x in per_config.values()),
                  learned_success=mean(x for x, _ in pairs), baseline_success=mean(y for _, y in pairs),
                  paired_difference=mean(diffs))
    if len(diffs) > 1:
        rng = random.Random(seed)
        n = len(diffs)
        samples = sorted(mean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(resamples))
        result["configuration_cluster_ci95"] = [samples[int(.025*resamples)],
                                                 samples[min(resamples-1, int(.975*resamples))]]
    else:
        result["configuration_cluster_ci95"] = None
    return result
