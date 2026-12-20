"""Summarize post-hoc selector reasoning; never score as a held-out experiment."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path


def summarize(folder: Path) -> dict:
    paths=sorted(folder.glob("shard-*.jsonl"))
    if len(paths)!=12:
        raise ValueError(f"Need 12 diagnostic shards, got {len(paths)}")
    rows=[json.loads(line) for path in paths for line in path.read_text().splitlines()
          if line.strip()]
    configs=[r["configuration_id"] for r in rows]
    if len(rows)!=24 or len(set(configs))!=24:
        raise ValueError(f"Expected 24 unique replay configurations, got {len(rows)}")
    if any(r.get("study")!="EXPLORATORY_REPLAY_NOT_REGISTERED" or
           r.get("prior_test_configuration_reused") is not True for r in rows):
        raise ValueError("Cannot mix registered and exploratory data")
    by_reason=Counter(r["selector"]["reason"] for r in rows)
    by_eligible=Counter(len(r["selector"]["eligible_actions"]) for r in rows)
    unconstrained=Counter(r["selector"].get("unconstrained_choice") or "NOT_COMPUTED"
                          for r in rows)
    out_of_range=Counter(k for r in rows for k in
                         r["selector"].get("feature_range_failures",{}))
    detections=sum(bool(r["detector_admitted"]) for r in rows)
    summary={
        "schema":"ot/stage6/selector-diagnostic/1",
        "status":"POSTHOC_REPLAY_NOT_HELDOUT_NOT_FOR_MODEL_SELECTION",
        "model_sha256":rows[0]["model_sha256"],
        "n_reused_configurations":24,
        "n_detected":detections,
        "model_reason_counts":dict(sorted(by_reason.items())),
        "eligible_action_count_histogram":dict(sorted(by_eligible.items())),
        "unconstrained_model_choice":dict(sorted(unconstrained.items())),
        "feature_outside_training_bounds":dict(sorted(out_of_range.items())),
        "observed_dispatches":dict(sorted(Counter(r["dispatched_action"] for r in rows).items())),
        "limits":["Each simulation repeats a known Stage 6 configuration.",
                  "No generalization or improvement claim; model unchanged.",
                  "Counterfactual unconstrained picks were not executed.",
                  "Selecting a safety-ineligible action is not a recommended fix."],
    }
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--records",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    summary=summarize(a.records)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(summary,sort_keys=True,indent=2)+"\n")
    print(json.dumps(summary,indent=2))
