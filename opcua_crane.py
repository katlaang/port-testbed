"""Crane telemetry and control over OPC UA (asyncua).

One server per laboratory instance exposes, for each crane, measured values (load, hoist speed,
motor current), its configuration (overload limit), counters, and its unit serial. Every value
carries a SourceTimestamp equal to the process time at which it was sampled (encoded as seconds
after 2026-01-01T00:00:00Z). Two methods change the overload limit: one under the Operations
object (never blocked) and one under the Engineering object (refused while the engineering path
is blocked).

The fault server serves stored snapshot values with their stored timestamps, so faults reach the
collector through a real OPC UA endpoint, as they do for Modbus and MQTT.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import threading
import time

from asyncua import Server, ua
from asyncua.sync import Client as SyncClient

import noise

NS = "urn:port-testbed"
EPOCH = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
MEASURED = ("Load_t", "HoistSpeed_mps", "MotorCurrent_A")
CONFIG = ("OverloadLimit_t",)
COUNTERS = ("LiftCount", "RejectedCount")
NODES = MEASURED + CONFIG + COUNTERS + ("UnitSerial",)


def ts_of(t: float) -> dt.datetime:
    return EPOCH + dt.timedelta(seconds=t)


def t_of(stamp) -> float | None:
    if stamp is None:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=dt.timezone.utc)
    return (stamp - EPOCH).total_seconds()


class _Loop:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def run(self, coro, timeout=30):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)


async def _new_server(port: int, name: str):
    s = Server()
    await s.init()
    s.set_endpoint(f"opc.tcp://127.0.0.1:{port}/{name}")
    s.set_server_name(name)
    s.set_security_policy([ua.SecurityPolicyType.NoSecurity])
    idx = await s.register_namespace(NS)
    return s, idx


def _dv(value, t: float | None) -> ua.DataValue:
    vt = ua.VariantType.String if isinstance(value, str) else (
        ua.VariantType.Int64 if isinstance(value, int) and not isinstance(value, bool) else ua.VariantType.Double)
    v = value if vt != ua.VariantType.Double else float(value)
    return ua.DataValue(ua.Variant(v, vt), SourceTimestamp=ts_of(t) if t is not None else None,
                        ServerTimestamp=dt.datetime.now(dt.timezone.utc))


class CraneServer:
    """Live crane endpoint bound to the simulation."""

    def __init__(self, sim, port: int):
        self.sim = sim
        self.port = port
        self.ews_blocked = False
        self.call_log: list[dict] = []
        self.L = _Loop()
        self.L.run(self._start())

    async def _start(self):
        self.server, idx = await _new_server(self.port, "crane")
        self.vars = {}
        for c in self.sim.process.cranes:
            obj = await self.server.nodes.objects.add_object(idx, c.crane_id)
            for n in NODES:
                init = self.sim.serials[c.crane_id] if n == "UnitSerial" else (0 if n in COUNTERS else 0.0)
                self.vars[(c.crane_id, n)] = await obj.add_variable(idx, n, init)
        for who in ("Operations", "Engineering"):
            obj = await self.server.nodes.objects.add_object(idx, who)
            await obj.add_method(idx, "SetOverloadLimit", self._setter(who),
                                 [ua.VariantType.String, ua.VariantType.Double], [ua.VariantType.Boolean])
        await self.server.start()

    def _setter(self, who):
        async def set_limit(_parent, crane_id, value):
            cid, val = crane_id.Value, value.Value
            with self.sim.lock:
                ok = not (who == "Engineering" and self.ews_blocked)
                if ok:
                    for c in self.sim.process.cranes:
                        if c.crane_id == cid or cid == "*":
                            c.overload_limit_t = float(val)
                self.call_log.append({"t": self.sim.process.t, "source": who, "crane_id": cid, "value": val, "accepted": ok})
            return [ua.Variant(ok, ua.VariantType.Boolean)]
        return set_limit

    def publish(self):
        """Push current (noisy) measurements, with process-time source timestamps."""
        with self.sim.lock:
            t = self.sim.process.t
            cfg = self.sim.cfg
            rows = []
            for c in self.sim.process.cranes:
                rows += [((c.crane_id, "Load_t"), max(0.0, c.load_t + noise.gauss(cfg, f"load_t:{c.crane_id}", t))),
                         ((c.crane_id, "HoistSpeed_mps"), c.speed),
                         ((c.crane_id, "MotorCurrent_A"), (c.current_a + noise.gauss(cfg, f"current_a:{c.crane_id}", t))
                          if t >= c.halted_until else 0.0),
                         ((c.crane_id, "OverloadLimit_t"), c.overload_limit_t),
                         ((c.crane_id, "LiftCount"), int(c.lifts)), ((c.crane_id, "RejectedCount"), int(c.rejected)),
                         ((c.crane_id, "UnitSerial"), self.sim.serials[c.crane_id])]

        if self.sim.cfg.get("crane_atomic_io"):
            aspace = self.server.iserver.aspace

            async def write_atomic():
                # Address-space writes only suspend for datachange subscriptions, which this server
                # has none of, so no Read request can interleave with this sample.
                for key, val in rows:
                    status = await aspace.write_attribute_value(self.vars[key].nodeid, ua.AttributeIds.Value, _dv(val, t))
                    if not status.is_good():
                        raise RuntimeError(f"crane write refused for {key}: {status}")
            self.L.run(write_atomic())
            return

        async def write():
            for key, val in rows:
                await self.vars[key].write_value(_dv(val, t))
        self.L.run(write())

    def stop(self):
        try:
            self.L.run(self.server.stop(), timeout=10)
        finally:
            self.L.stop()


class FaultServer:
    """OPC UA endpoint that serves a stored crane image (values and source timestamps)."""

    def __init__(self, port: int, crane_ids: list[str]):
        self.port = port
        self.crane_ids = crane_ids
        self.L = _Loop()
        self.L.run(self._start())

    async def _start(self):
        self.server, idx = await _new_server(self.port, "crane")
        self.vars = {}
        for cid in self.crane_ids:
            obj = await self.server.nodes.objects.add_object(idx, cid)
            for n in NODES:
                init = "" if n == "UnitSerial" else (0 if n in COUNTERS else 0.0)
                self.vars[(cid, n)] = await obj.add_variable(idx, n, init)
        await self.server.start()

    def serve(self, image: dict | None):
        """image: {crane_id: {node: value, "ts": t}} ; a crane absent from the image reads as Bad."""
        async def write():
            for cid in self.crane_ids:
                for n in NODES:
                    var = self.vars[(cid, n)]
                    if image is None or cid not in image or n not in image[cid]:
                        await var.write_value(ua.DataValue(StatusCode=ua.StatusCode(ua.StatusCodes.BadNoCommunication)))
                    else:
                        await var.write_value(_dv(image[cid][n], image[cid].get("ts")))
        self.L.run(write())

    def stop(self):
        try:
            self.L.run(self.server.stop(), timeout=10)
        finally:
            self.L.stop()


def read_cranes(port: int, crane_ids: list[str], timeout: float = 2.0, atomic: bool = False) -> dict | None:
    """Read every crane's nodes with a standard OPC UA client. Missing or bad values are omitted;
    an unreachable server returns None. With atomic=True every node of every crane is read in a
    single Read service request, so the values come from one server sample."""
    c = SyncClient(f"opc.tcp://127.0.0.1:{port}/crane", timeout=timeout)
    try:
        c.connect()
    except Exception:  # noqa: BLE001
        return None
    try:
        idx = c.get_namespace_index(NS)
        if atomic:
            return _read_atomic(c, idx, crane_ids)
        out = {}
        for cid in crane_ids:
            vals, stamps = {}, []
            for n in NODES:
                try:
                    dv_ = c.nodes.objects.get_child([f"{idx}:{cid}", f"{idx}:{n}"]).read_data_value(raise_on_bad_status=False)
                except Exception:  # noqa: BLE001
                    continue
                if dv_.StatusCode is not None and not dv_.StatusCode.is_good():
                    continue
                vals[n] = dv_.Value.Value
                if n in MEASURED:
                    stamps.append(t_of(dv_.SourceTimestamp))
            if vals:
                vals["ts"] = min(s for s in stamps if s is not None) if any(s is not None for s in stamps) else None
                out[cid] = vals
        return out
    finally:
        try:
            c.disconnect()
        except Exception:  # noqa: BLE001
            pass


def _read_atomic(c, idx, crane_ids):
    keys, nodes = [], []
    for cid in crane_ids:
        try:
            obj = c.nodes.objects.get_child([f"{idx}:{cid}"])
        except Exception:  # noqa: BLE001
            continue
        for n in NODES:
            try:
                nodes.append(obj.get_child([f"{idx}:{n}"]))
                keys.append((cid, n))
            except Exception:  # noqa: BLE001
                continue
    if not nodes:
        return {}
    out, stamps = {}, {}
    for (cid, n), dv_ in zip(keys, c.read_attributes(nodes)):
        if dv_.StatusCode is not None and not dv_.StatusCode.is_good():
            continue
        out.setdefault(cid, {})[n] = dv_.Value.Value
        if n in MEASURED:
            stamps.setdefault(cid, []).append(t_of(dv_.SourceTimestamp))
    for cid, vals in out.items():
        st = [x for x in stamps.get(cid, []) if x is not None]
        vals["ts"] = min(st) if st else None
    return out


def call_set_limit(port: int, who: str, crane_id: str, value: float) -> bool:
    c = SyncClient(f"opc.tcp://127.0.0.1:{port}/crane", timeout=2.0)
    try:
        c.connect()
        idx = c.get_namespace_index(NS)
        obj = c.nodes.objects.get_child([f"{idx}:{who}"])
        return bool(obj.call_method(obj.get_child([f"{idx}:SetOverloadLimit"]), crane_id, float(value)))
    except Exception:  # noqa: BLE001
        return False
    finally:
        try:
            c.disconnect()
        except Exception:  # noqa: BLE001
            pass


def wait_port(port: int, timeout: float = 10.0):
    end = time.monotonic() + timeout
    import socket
    while time.monotonic() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
