# VectorBench

A standalone SimConnect test server for flight simulation applications.

**Development status:** Phase 1 prototype. The protocol currently supports a limited set of telemetry requests, with synthetic values and empty facility and traffic lists. See [specification](SPECIFICATION.md).

## Run

With Python 3.12 or newer and MSFS closed, in PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m vectorbench --altitude 2000 --climb-rate 600
```

Use LocalTC's explicit MSFS simulator setting and built-in connection in a test profile. The server listens on loopback port 500 by default. Stop with Ctrl+C. Close other SimConnect clients before testing.

## Test

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

No runtime dependencies are required. The current prototype uses fixed coordinates while the altitude changes. Airport facilities, full aircraft controls and traffic simulation are planned milestones.

## LocalTC compatibility

The optional `tests/check_localtc.py` script uses LocalTC's own live bridge and TCP client on an isolated port. Run it with LocalTC's Python environment and its development source directory on PYTHONPATH. The check verifies the aircraft identity, coordinates and a 2,000 to 3,000 ft altitude update.

This is a bridge-level check. The desktop workflow, default port discovery, long-running sessions and reconnect acceptance tests remain pending.
