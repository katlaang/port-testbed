"""Stage 4 laboratory instance: the stage 3 laboratory with replaceable controller programs.

A program download over the engineering path is modelled as a guarded call on the instance,
refused while the engineering path is blocked, in the same way as engineering-path writes. It is
not modelled as a protocol exchange; the configuration endpoints are unchanged.
"""
from __future__ import annotations

import process_v4
from sim import Sim


class SimV4(Sim):
    def __init__(self, cfg: dict, base_port: int, speed: float = 200.0):
        super().__init__(cfg, base_port, speed)
        with self.lock:
            process_v4.upgrade(self.process)
        self.download_log: list[dict] = []

    def download_program(self, target: str, tampered: bool, source: str) -> bool:
        """Load a controller program. target is 'plc' or 'cranes'. Refused from the engineering
        workstation while the engineering path is blocked."""
        with self.lock:
            blocked = self.plc.ews_blocked if target == "plc" else (
                self.crane_server is not None and self.crane_server.ews_blocked)
            ok = not (source == "ews" and blocked)
            if ok:
                if target == "plc":
                    self.process.tanks.logic_tampered = tampered
                else:
                    for c in self.process.cranes:
                        c.logic_tampered = tampered
            self.download_log.append({"t": self.process.t, "target": target, "tampered": tampered,
                                      "source": source, "accepted": ok})
        return ok
