"""Excluded physical smoke fixture for Stage 6; never use confirmatory plan IDs."""
from __future__ import annotations

import json

from ot_stage6_arm import run_arm_v6
from plan_v4 import create_plan_v4
from plan import plan_digest
from ot_stage6_plan import create_plan_v6


def main():
    cfg = create_plan_v4(999123, 1, "SMK6")[0]
    cfg["configuration_id"] = "TS6-SMOKE-EXCLUDED"
    cfg["simulated_operator_approval"] = True
    out = run_arm_v6(cfg, "evidence_rule", 0, 26000, speed=200.0)
    assert out["configuration_id"] == "TS6-SMOKE-EXCLUDED"
    assert out["process_witness"]["samples"] > 2
    assert out["verdict_status"] in ("VERIFIED", "NOT_VERIFIED", "INDETERMINATE", "NOT_APPLICABLE")
    print('UNSCORED_STAGE6_PLAN_DIGEST=' + plan_digest(create_plan_v6()))
    print(json.dumps({"status": "EXCLUDED_ENGINEERING_SMOKE", "decision": out["governed_action"],
                      "verdict": out["verdict_status"], "witness": out["process_witness"]}, default=str))


if __name__ == "__main__":
    main()
