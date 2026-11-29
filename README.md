# Port terminal testbed

A laboratory for studying telemetry integrity and recommend-only defense in a simulated port
terminal. It combines industrial control (a liquid bulk tank farm on Modbus TCP) and connected
devices (a refrigerated container fleet on MQTT), with an independent oracle that reads the
physical process directly.

Everything runs locally on one machine, with no hardware and no external network. Process time
runs faster than wall time, so one arm takes about 25 seconds.

## Components

| File | Role |
|---|---|
| `process.py` | Physical models: tanks (mass balance, interlock, pump control) and reefers (thermal model). Ground truth for the oracle. |
| `modbus_plc.py` | Tank PLC: a minimal Modbus TCP server (function codes 3, 4, 6, 16) with an operations port and a blockable engineering port. |
| `sim.py` | Real-time runner, embedded MQTT broker and reefer gateway. |
| `faults.py` | Telemetry faults served from real snapshots through a Modbus proxy and an MQTT relay. |
| `collector.py` | Collection with the standard pymodbus client and an MQTT subscriber. |
| `gates.py` | Syntactic gate, and a consistency gate with physical-law and asset-inventory checks. |
| `arm.py` | One arm: incident, pre-action collection, action, oracle. |
| `features.py` | Operator-observable features for the selector. |
| `plan.py` | Seeded, balanced configuration plan. |
| `run_smoke.py` | Engineering smoke run (seed 999, excluded from studies). |

## Run

```
pip install -r requirements.txt
python -m unittest test_port -v
python run_smoke.py --configs 2 --output smoke.json
```

## Research discipline

Study protocols are committed before data collection and frozen with hashes; results are
reported whether favorable or not. See `PROTOCOL_STAGE1_DRAFT.md`.

## License

Apache-2.0. Copyright Eunice Kamau.
