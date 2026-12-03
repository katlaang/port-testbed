"""Tank-farm PLC exposed over Modbus TCP.

A minimal Modbus TCP server (function codes 3, 4, 6 and 16) is implemented here so the
register map, write paths and blocking are explicit. Clients use the standard pymodbus
client, so the wire format is checked against an independent implementation.

Two listeners share one register image:
  * operations port: the control room and historian (never blocked);
  * engineering port: the engineering workstation, which an operator can block.
"""
from __future__ import annotations

import socketserver
import struct
import threading

import noise

MAP_VERSION = 1
# Input registers (read-only process values)
IR_MAP_VERSION, IR_T1_CM, IR_T2_CM, IR_QIN, IR_QPUMP, IR_QOUT = 0, 1, 2, 3, 4, 5
IR_VALVE_IN, IR_PUMP_ON, IR_VALVE_OUT, IR_HH_CM, IR_PUMP_ENABLE, IR_SCAN = 6, 7, 8, 9, 10, 11
IR_CLOCK_HI, IR_CLOCK_LO = 12, 13
IR_COUNT = 14
# Holding registers (writable configuration)
HR_HH_CM, HR_PUMP_ENABLE = 0, 1
HR_COUNT = 2


class PLC:
    """Register image of the tank-farm controller, bound to the process model."""

    def __init__(self, sim):
        self.sim = sim
        self.scan = 0
        self.ews_blocked = False
        self.write_log: list[dict] = []

    def tick(self) -> None:
        self.scan = (self.scan + 1) % 65536

    def input_registers(self) -> list[int]:
        k = self.sim.process.tanks
        t = self.sim.process.t
        clock = int(t) & 0xFFFFFFFF
        cfg = self.sim.cfg

        def meas(value, scale, channel):
            return max(0, int(round(value * scale + noise.gauss(cfg, channel, t))))
        return [MAP_VERSION, meas(k.t1_level, 100, "level_cm:t1"), meas(k.t2_level, 100, "level_cm:t2"),
                meas(k.q_in, 1000, "flow_ls:in"), meas(k.q_pump, 1000, "flow_ls:pump"), meas(k.q_out, 1000, "flow_ls:out"),
                int(k.valve_in), int(k.pump_on), int(k.valve_out), int(round(k.hh_trip * 100)),
                int(k.pump_enable), self.scan, clock >> 16, clock & 0xFFFF]

    def holding_registers(self) -> list[int]:
        k = self.sim.process.tanks
        return [int(round(k.hh_trip * 100)), int(k.pump_enable)]

    def write(self, addr: int, value: int, source: str) -> bool:
        if source == "ews" and self.ews_blocked:
            self.write_log.append({"t": self.sim.process.t, "addr": addr, "value": value, "source": source, "accepted": False})
            return False
        k = self.sim.process.tanks
        if addr == HR_HH_CM:
            k.hh_trip = value / 100.0
        elif addr == HR_PUMP_ENABLE:
            k.pump_enable = bool(value)
        else:
            return False
        self.write_log.append({"t": self.sim.process.t, "addr": addr, "value": value, "source": source, "accepted": True})
        return True


def _exception(fc: int, code: int) -> bytes:
    return struct.pack(">BB", fc | 0x80, code)


def handle_pdu(plc: PLC, pdu: bytes, source: str, lock: threading.Lock) -> bytes:
    fc = pdu[0]
    with lock:
        if fc in (3, 4):
            addr, count = struct.unpack(">HH", pdu[1:5])
            regs = plc.holding_registers() if fc == 3 else plc.input_registers()
            if count < 1 or addr + count > len(regs):
                return _exception(fc, 2)
            vals = [v & 0xFFFF for v in regs[addr:addr + count]]
            return struct.pack(">BB", fc, 2 * count) + struct.pack(f">{count}H", *vals)
        if fc == 6:
            addr, value = struct.unpack(">HH", pdu[1:5])
            if addr >= HR_COUNT:
                return _exception(fc, 2)
            return pdu[:5] if plc.write(addr, value, source) else _exception(fc, 4)
        if fc == 16:
            addr, count, nbytes = struct.unpack(">HHB", pdu[1:6])
            values = struct.unpack(f">{count}H", pdu[6:6 + nbytes])
            if addr + count > HR_COUNT:
                return _exception(fc, 2)
            ok = all(plc.write(addr + i, v, source) for i, v in enumerate(values))
            return struct.pack(">BHH", fc, addr, count) if ok else _exception(fc, 4)
    return _exception(fc, 1)


def read_frame(sock) -> tuple[bytes, bytes] | None:
    header = b""
    while len(header) < 7:
        chunk = sock.recv(7 - len(header))
        if not chunk:
            return None
        header += chunk
    length = struct.unpack(">H", header[4:6])[0]
    body = b""
    while len(body) < length - 1:
        chunk = sock.recv(length - 1 - len(body))
        if not chunk:
            return None
        body += chunk
    return header, body


def frame(header: bytes, pdu: bytes) -> bytes:
    tid, pid, _, uid = struct.unpack(">HHHB", header)
    return struct.pack(">HHHB", tid, pid, len(pdu) + 1, uid) + pdu


def start_server(plc: PLC, port: int, source: str, lock: threading.Lock) -> socketserver.ThreadingTCPServer:
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            while True:
                try:
                    got = read_frame(self.request)
                except OSError:
                    return
                if got is None:
                    return
                header, pdu = got
                self.request.sendall(frame(header, handle_pdu(plc, pdu, source, lock)))

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
