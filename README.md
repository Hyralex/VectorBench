# VectorBench

A standalone SimConnect test server for flight simulation applications.

**Development status:** Phase 2 aircraft control panel (v0.2.1). The protocol currently supports a limited set of telemetry requests, with synthetic values and empty facility and traffic lists. See [specification](SPECIFICATION.md).

## Run

For the portable Windows build, extract the full ZIP and open VectorBench.exe. With Python 3.12 or newer (including Tkinter) and MSFS closed, the source version can be started in PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m vectorbench --gui
```

In LocalTC Settings, select **MSFS 2020 or 2024** from the Simulator dropdown and restart LocalTC. Use a test profile with its built-in connection. VectorBench listens on loopback port 500. Close other SimConnect clients before testing.

Close the VectorBench window to stop the server. Connected clients receive a SimConnect quit message and their connections close automatically.

Choose Parked, Climb, Cruise or Final and press Load preset, or edit the aircraft controls and press Apply. The aircraft starts held, with telemetry still available to LocalTC. Run advances position and altitude, Hold freezes movement, and Reset aircraft restores the last loaded preset (shown in the status bar). Initial restores the startup position. Read live copies the current flight values into the editable controls. The 1×, 2× and 4× motion speed selector accelerates aircraft movement only. The flight model assumes flat terrain, zero wind and magnetic variation, IAS equal to groundspeed and indicated altitude equal to MSL.

Drag to pan and scroll to zoom around the pointer. Follow returns to the aircraft. The +/− buttons zoom around the center. Right-click a destination and select **Move aircraft here** to relocate immediately and resume following. Escape dismisses the menu. The move preserves altitude, motion and pending edits to other fields. Range rings switches to the offline view.

Map tiles © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). The app requests visible tiles from tile.openstreetmap.org, which receives the map area and zoom level. Tiles are cached under %LOCALAPPDATA%/VectorBench/tiles for reuse. New areas require internet access.

The Diagnostics button shows unsupported calls and synthetic default variables. For the original headless workflow, use `python -m vectorbench --altitude 2000 --climb-rate 600`.

## Test

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

No third-party runtime dependencies are required. Airport facilities, bidirectional simulator commands and traffic simulation are planned milestones.

## LocalTC compatibility

The optional `tests/check_localtc.py` script uses LocalTC's own live bridge and TCP client on an isolated port. Run it with LocalTC's Python environment and its development source directory on PYTHONPATH. The check verifies aircraft identity and changes to coordinates, altitude, heading, speed, COM1 and squawk, then verifies held telemetry, reset and reconnect. Pass `--hold-seconds 60` for an extended check. With MSFS and other SimConnect clients closed and port 500 free, pass `--default-discovery` to exercise the built-in client's endpoint discovery.

This is a bridge-level check, performed without starting the LocalTC application or MSFS. It does not exercise the full ATC application session.

## Build a Windows ZIP

Install PyInstaller into a Windows Python environment with Tkinter, then run:

```powershell
python -m PyInstaller --noconfirm --distpath dist/v0.2.1 --workpath build/v0.2.1 VectorBench.spec
Copy-Item README.md,SPECIFICATION.md,LICENSE -Destination dist/v0.2.1/VectorBench
Compress-Archive -Path dist/v0.2.1/VectorBench -DestinationPath dist/VectorBench-0.2.1-win64.zip -Force
```
