"""Real-time runner for one arm: the process model, the PLC on Modbus TCP, an MQTT broker and
the reefer gateway, all on localhost. Process time runs `speed` times faster than wall time.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time

import paho.mqtt.client as mqtt
from amqtt.broker import Broker

import modbus_plc as mb
import noise
from process import build

DT = 2.0                 # process seconds per simulation step
REEFER_PERIOD = 30.0     # process seconds between reefer reports
CRANE_PERIOD = 4.0       # process seconds between crane value updates
RAW_TOPIC, CMD_TOPIC = "port/reefer/raw", "port/reefer/cmd"


def mqtt_client(port: int, cid: str) -> mqtt.Client:
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    c.connect("127.0.0.1", port)
    c.loop_start()
    return c


class Broker_:
    """Embedded MQTT broker on its own event loop."""

    def __init__(self, port: int):
        self.loop = asyncio.new_event_loop()
        cfg = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
               "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}}
        ready = threading.Event()

        def run():
            asyncio.set_event_loop(self.loop)
            self.broker = Broker(cfg, loop=self.loop)
            self.loop.run_until_complete(self.broker.start())
            ready.set()
            self.loop.run_forever()
        threading.Thread(target=run, daemon=True).start()
        if not ready.wait(10):
            raise RuntimeError("MQTT broker did not start")

    def stop(self):
        fut = asyncio.run_coroutine_threadsafe(self.broker.shutdown(), self.loop)
        try:
            fut.result(5)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)


class ReeferGateway:
    """Publishes every container's state and applies setpoint commands. Commands from the
    engineering workstation (source 'ews') are refused while the engineering path is blocked."""

    def __init__(self, sim, port: int):
        self.sim = sim
        self.ews_blocked = False
        self.seq = {r.container_id: 0 for r in sim.process.fleet.reefers}
        self.command_log: list[dict] = []
        self.client = mqtt_client(port, "reefer-gateway")
        self.client.on_message = self._on_command
        self.client.subscribe(CMD_TOPIC + "/#")

    def _on_command(self, _c, _u, msg):
        try:
            body = json.loads(msg.payload)
            cid = msg.topic.rsplit("/", 1)[1]
            with self.sim.lock:
                accepted = not (body.get("source") == "ews" and self.ews_blocked)
                if accepted:
                    self.sim.process.fleet.by_id(cid).setpoint = float(body["setpoint"])
                self.command_log.append({"t": self.sim.process.t, "container_id": cid, "setpoint": body["setpoint"],
                                         "source": body.get("source"), "accepted": accepted})
        except (ValueError, KeyError, StopIteration):
            pass

    def publish_all(self):
        with self.sim.lock:
            t = self.sim.process.t
            msgs = []
            for r in self.sim.process.fleet.reefers:
                self.seq[r.container_id] += 1
                msgs.append((r.container_id, {
                    "schema": "reefer_v1", "container_id": r.container_id,
                    "unit_serial": self.sim.serials[r.container_id],
                    "temp_c": round(r.temp + noise.gauss(self.sim.cfg, f"temp_c:{r.container_id}", t), 2),
                    "setpoint_c": round(r.setpoint, 2),
                    "power": r.power and t >= self.sim.process.fleet.halted_until,
                    "compressor": r.compressor and t >= self.sim.process.fleet.halted_until,
                    "ts": round(t, 1), "seq": self.seq[r.container_id]}))
        for cid, body in msgs:
            self.client.publish(f"{RAW_TOPIC}/{cid}", json.dumps(body))


class Sim:
    """One running laboratory instance."""

    def __init__(self, cfg: dict, base_port: int, speed: float = 200.0):
        self.cfg, self.speed = cfg, speed
        self.lock = threading.Lock()
        self.process = build(cfg)
        ids = [cid for cid, _ in cfg["reefers"]] + [cid for cid, _ in cfg.get("cranes", [])]
        self.serials = {cid: "SN-" + hashlib.sha256(f"{cfg['configuration_id']}|{cid}".encode()).hexdigest()[:10]
                        for cid in ids}
        self.ports = {"ops": base_port, "ews": base_port + 1, "proxy": base_port + 2, "mqtt": base_port + 3,
                      "opcua": base_port + 4, "opcua_proxy": base_port + 5}
        self.plc = mb.PLC(self)
        self.servers = [mb.start_server(self.plc, self.ports["ops"], "ops", self.lock),
                        mb.start_server(self.plc, self.ports["ews"], "ews", self.lock)]
        self.broker = Broker_(self.ports["mqtt"])
        self.gateway = ReeferGateway(self, self.ports["mqtt"])
        self.crane_server = None
        if self.process.cranes:
            import opcua_crane
            self.crane_server = opcua_crane.CraneServer(self, self.ports["opcua"])
            self.crane_server.publish()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        next_pub = 0.0
        next_crane = 0.0
        wall_step = DT / self.speed
        deadline = time.monotonic()
        while not self._stop.is_set():
            with self.lock:
                self.process.step(DT)
                self.plc.tick()
                t = self.process.t
            if t >= next_pub:
                self.gateway.publish_all()
                next_pub = t + REEFER_PERIOD
            if self.crane_server is not None and t >= next_crane:
                self.crane_server.publish()
                next_crane = t + CRANE_PERIOD
            deadline += wall_step
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)

    def now(self) -> float:
        with self.lock:
            return self.process.t

    def wait_until(self, t: float, timeout: float = 120.0):
        end = time.monotonic() + timeout
        while self.now() < t:
            if time.monotonic() > end:
                raise TimeoutError(f"process time {t} not reached")
            time.sleep(0.002)

    def stop(self):
        self._stop.set()
        self._thread.join(5)
        for s in self.servers:
            s.shutdown()
            s.server_close()
        self.gateway.client.loop_stop()
        self.gateway.client.disconnect()
        if self.crane_server is not None:
            self.crane_server.stop()
        self.broker.stop()
