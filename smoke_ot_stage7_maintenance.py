"""Excluded physical-simulator smoke for signed maintenance during isolation.

This is a new, explicitly excluded engineering demonstration, not a
Stage 7 confirmatory incident trial. No non-loopback target is contacted.
"""
from __future__ import annotations

import base64
import json
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from plan_v4 import create_plan_v4
from sim import CMD_TOPIC, mqtt_client
from sim_v4 import SimV4
from ot_stage6_governance import canonical_bytes
from ot_stage7_reefer_auth import MaintenancePermit, ReeferCommandAuthorizer, bind_authenticated_reefer_gateway


def wait_messages(sim, n, timeout=6.0):
    start=time.monotonic()
    while time.monotonic()-start < timeout:
        with sim.lock:
            if len(sim.gateway.command_log) >= n:
                return dict(sim.gateway.command_log[n-1])
        time.sleep(.01)
    raise RuntimeError(f"Timed out awaiting {n} command records")


def run():
    cfg=create_plan_v4(985312,1,"SMK7")[0]
    cfg["configuration_id"]="TS7-MAINT-SMOKE-EXCLUDED"
    sim=SimV4(cfg, 29000, speed=60.0)
    key=Ed25519PrivateKey.generate()
    pub=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
    cid, initial=cfg["reefers"][0]
    approved=4.0 if initial < 0 else -18.0
    client=None
    try:
        sim.start()
        with sim.lock:
            now=float(sim.process.t)
            sim.gateway.ews_blocked=True
        auth=ReeferCommandAuthorizer(
            {"ops-lab": pub},
            {"signed-cargo": MaintenancePermit(
                "signed-cargo", {cid: approved}, now-10, now+400)})
        bind_authenticated_reefer_gateway(sim,auth)
        client=mqtt_client(sim.ports["mqtt"],"stage7-ops-smoke")
        # Forged role claim MUST NOT bypass simulated EWS isolation.
        client.publish(f"{CMD_TOPIC}/{cid}",
                       json.dumps({"source":"ops","setpoint":55}).encode(),qos=1)
        row=wait_messages(sim,1)
        assert row["accepted"] is False and row["code"]=="UNSIGNED_OPERATIONS_CLAIM", row
        with sim.lock:
            assert sim.process.fleet.by_id(cid).setpoint==initial
            now=float(sim.process.t)
        signed={"source":"ops","target":cid,"setpoint":approved,
                "key_id":"ops-lab","permit_id":"signed-cargo","nonce":"one-operation",
                "issued_at_s":now-1,"expires_at_s":now+120}
        signed["signature_b64"]=base64.b64encode(key.sign(canonical_bytes(signed))).decode()
        client.publish(f"{CMD_TOPIC}/{cid}",json.dumps(signed).encode(),qos=1)
        good=wait_messages(sim,2)
        assert good["accepted"] is True and good["code"]=="SIGNED_PERMITTED_OPERATIONS_CHANGE",good
        with sim.lock:
            assert sim.process.fleet.by_id(cid).setpoint==approved
        client.publish(f"{CMD_TOPIC}/{cid}",json.dumps(signed).encode(),qos=1)
        replay=wait_messages(sim,3)
        assert replay["accepted"] is False and replay["code"]=="OPERATION_REPLAY",replay
        print(json.dumps({"status":"EXCLUDED_ENGINEERING_SMOKE","simulated_only":True,
                          "unsigned_impersonation":"REJECTED",
                          "signed_approved_maintenance":"ACCEPTED",
                          "replay":"REJECTED",
                          "asset":cid}))
    finally:
        if client:
            client.loop_stop()
            client.disconnect()
        sim.stop()


if __name__=="__main__":
    run()
