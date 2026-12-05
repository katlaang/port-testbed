"""Stage 5 configuration plan: false alarms. The stage 4 plan generator with every incident
replaced by a false alarm: an alert is raised and answered at the response time, but nothing was
tampered with. Noise levels stay balanced and a planned cargo change still alternates, because
blocking the engineering path and restarting both cost something only through ordinary
operations. The plan never reads outcomes."""
from __future__ import annotations

from plan import plan_digest  # noqa: F401  (re-exported for the runners)
from plan_v4 import create_plan_v4


def create_plan_v5(seed: int, n: int, prefix: str) -> list[dict]:
    return [dict(c, incident="false_alarm", incident_class="false_alarm", persistent=False)
            for c in create_plan_v4(seed, n, prefix)]
