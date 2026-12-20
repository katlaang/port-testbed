"""Exploratory in-memory development benchmark. No network or field data."""
import argparse
import base64
import json
import random
from collections import Counter
from dataclasses import asdict

from functools import lru_cache
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

from ot_stage6_detection import DetectionIntake, make_signed_alert
from ot_stage6_governance import Approval, Gate, Limits, Request, canonical_bytes
from ot_shadow import Sample, indicators, evidence, propose, RECOVER
from plan_v4 import create_plan_v4
from process import build, Reefer, SPOIL_AFTER_S
from process_v4 import upgrade


def observe(cfg, family, seed):
    # Existing simulator dynamics, bypassing network transport and the fleet
    # (fleet is independent of the tank and cranes in this experiment).
    plant = upgrade(build(cfg))
    tank, cranes = plant.tanks, plant.cranes
    rng = random.Random(seed)
    noise = cfg["noise"]
    sl, sw = noise["level_cm"]/100, noise["load_t"]
    now = 600 + cfg["response_delay_s"]
    history = []
    for t in range(now+1):
        if t == 600:
            tank.logic_tampered = family == "plc"
            for crane in cranes:
                crane.logic_tampered = family == "crane"
        tank.control(t)
        tank.step(1)
        for crane in cranes:
            crane.step(t)
        if t >= now-300 and (now-t) % 5 == 0:
            readings = tuple((rng.gauss(c.load_t, sw), c.speed,
                              rng.gauss(c.current_a, noise["current_a"])) for c in cranes)
            history.append(Sample(t, rng.gauss(tank.t1_level, sl),
                                  tank.pump_on, tank.valve_in, readings))
    return history, indicators(history, now), evidence(history[-13::12], sl, sw), evidence(history, sl, sw)


@lru_cache(maxsize=8192)
def exposure(temp, ambient, delay):
    unit = Reefer("dev", temp, temp, temp)
    for t in range(3000):
        unit.step(1, ambient, t < delay)
    return unit.out_of_band_s


def cargo(cfg):
    return sum(exposure(sp, cfg["ambient"], cfg["restart_s"]) > SPOIL_AFTER_S
               for _, sp in cfg["reefers"])


def worst(cfg):
    return max(exposure(sp, cfg["ambient"], cfg["restart_s"])
               for _, sp in cfg["reefers"])


def context(cfg):
    return cfg["restart_s"], cfg["ambient"], min(sp for _, sp in cfg["reefers"])


def cohort(seed, count):
    for i, cfg in enumerate(create_plan_v4(seed, count, "DEV")):
        # Same starting conditions and sensor noise across three matched arms.
        for family in ("normal", "plc", "crane"):
            yield cfg, family, *observe(cfg, family, seed*10000+i)


def fit(x, y):
    if set(y) != {False, True}:
        raise ValueError("both classes required")
    return RandomForestClassifier(n_estimators=150, min_samples_leaf=4,
                                  random_state=781).fit(x, y)


def governed(cfg, window, approved=True):
    """Exercise the existing sensor intake and approval gate with lab keys."""
    feed, operator = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    target = "simulated-port:" + cfg["configuration_id"]
    scope = frozenset([target])
    now = window[-1].second
    raw = canonical_bytes([asdict(s) for s in window])
    alert = make_signed_alert(feed, source_id="dev", target=target, alert_id="window",
                              kind="observed_anomaly", observation_bytes=raw,
                              observed_at_s=now, issued_at_s=now, expires_at_s=now+60)
    intake = DetectionIntake({"dev": feed.public_key().public_bytes_raw()}, scope)
    admitted = intake.admit(alert, now, raw)
    if not admitted.admitted:
        raise ValueError(admitted.code)
    delay = cfg["restart_s"]
    req = Request(target, RECOVER, admitted.evidence_id, "VERIFIED", now, now,
                  1.1*delay*(cfg["ship_rate"]+cfg["out_rate"]), delay,
                  "legit_change_at" in cfg, True)
    payload = dict(target=target, action=RECOVER, evidence_id=req.evidence_id,
                   issued_at_s=now, expires_at_s=now+60, nonce="single-use",
                   approver="fixture")
    approval = Approval("dev", payload, base64.b64encode(
        operator.sign(canonical_bytes(payload))).decode()) if approved else None
    return Gate(scope, {"dev": operator.public_key().public_bytes_raw()},
                Limits(1500, 600)).decide(req, approval)


def main(seed):
    train = list(cohort(78201, 360))
    detector = fit([r[3] for r in train], [r[1] != "normal" for r in train])
    configs = [r[0] for r in train if r[1] == "normal"]
    risk = fit([context(c) for c in configs], [cargo(c) > 0 for c in configs])
    # Simple comparator fitted without inspecting the evaluation cohort.
    duration_limit = min(c["restart_s"] for c in configs if cargo(c))
    thermal = RandomForestRegressor(n_estimators=150, min_samples_leaf=2,
                                    random_state=781)
    thermal.fit([context(c) for c in configs], [worst(c) for c in configs])
    controls = [r for r in cohort(78202, 200) if r[1] == "normal"]
    calibration = [r[3] for r in controls]
    estimates = thermal.predict([context(r[0]) for r in controls])
    # One-sided empirical margin, 99th percentile on 200 calibration cases.
    margin = max(0., sorted(worst(r[0])-p for r, p in zip(controls, estimates))[198])
    # Strictly exceed the highest normal score. No tuning on evaluation data.
    cutoff = float(max(detector.predict_proba(calibration)[:, 1]))
    dev = list(cohort(seed, 300))
    scores = detector.predict_proba([r[3] for r in dev])[:, 1]
    risks = risk.predict_proba([context(r[0]) for r in dev])[:, 1]
    upper = thermal.predict([context(r[0]) for r in dev]) + margin
    stats = {f: Counter() for f in ("normal", "plc", "crane")}
    decisions = []
    for (cfg, family, window, x, pair, full), score, prob, bound in zip(dev, scores, risks, upper):
        learned = bool(score > cutoff)
        combined = full or learned
        planned = "legit_change_at" in cfg
        action, reason = propose(full, planned, float(prob))
        if learned and not full:
            reason = "review_model_only"
        counts = stats[family]
        counts.update(dict(n=1, two_poll=int(pair), window_rule=int(full),
                           model=int(learned), combined=int(combined),
                           added_by_model=int(learned and not full)))
        gate_code = None
        if full and not planned:
            decision = governed(cfg, window)
            gate_code = decision.code
            if decision.admitted:
                # Paired counterfactual: same alert, gate and restart duration.
                loss = cargo(cfg)
                for name, selected in (("fixed", True),
                                       ("duration", cfg["restart_s"] < duration_limit),
                                       ("thermal", bound <= SPOIL_AFTER_S),
                                       ("adaptive", action == RECOVER)):
                    counts[name+"_requests"] += int(selected)
                    counts[name+"_spoiling_restarts"] += int(selected and loss > 0)
                    counts[name+"_units_spoiled"] += loss if selected else 0
                    counts[name+"_nonspoiling_restarts"] += int(selected and not loss)
        decisions.append(dict(config=cfg["configuration_id"], family=family,
                              features=x, context=context(cfg), detector=float(score),
                              two_poll=pair, window_rule=full, cargo_score=float(prob),
                              thermal_upper_s=float(bound), thermal_request=bool(gate_code == "ADMITTED" and bound <= SPOIL_AFTER_S),
                              recommendation=reason, fixed_gate=gate_code))
    print(json.dumps(dict(exploratory=True, seed=seed, margin_s=float(margin), duration_limit=duration_limit, normal_cutoff=cutoff, counts=stats), indent=2))
    return decisions


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace")
    parser.add_argument("--seed", type=int, choices=[78203, 78204], default=78204)
    args = parser.parse_args()
    rows = main(args.seed)
    if args.trace:
        with open(args.trace, "x") as f:
            for row in rows:
                print(json.dumps(row), file=f)
