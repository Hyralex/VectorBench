# VectorBench

A standalone SimConnect test server for flight simulation applications.

**Development status:** Phase 2 aircraft control panel. The protocol currently supports a limited set of telemetry requests, with synthetic values and empty facility and traffic lists. See [specification](SPECIFICATION.md).

## Run

For the portable Windows build, extract the full ZIP and open VectorBench.exe. With Python 3.12 or newer (including Tkinter) and MSFS closed, the source version can be started in PowerShell:

```powershell
$env:PYTHONPATH = "src"
python -m vectorbench --gui
```

In LocalTC Settings, select **MSFS 2020 or 2024** from the Simulator dropdown and restart LocalTC. Use a test profile with its built-in connection. VectorBench listens on loopback port 500. Close other SimConnect clients before testing.

Choose a preset or edit the aircraft controls and press Apply. The aircraft starts held, with telemetry still available to LocalTC. Run advances position and altitude, Hold freezes movement, and Reset aircraft restores the selected preset. Read live copies the current flight values into the editable controls. The motion speed selector accelerates aircraft movement only.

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

The optional `tests/check_localtc.py` script uses LocalTC's own live bridge and TCP client on an isolated port. Run it with LocalTC's Python environment and its development source directory on PYTHONPATH. The check verifies the aircraft identity and changes to coordinates, altitude, heading, speed, COM1 and squawk.

This is a bridge-level check. The Tk controls and packaged executable startup have also been smoke-tested on Windows. Default port discovery, extended sessions and reconnect acceptance tests remain pending.

## Build a Windows ZIP

Install PyInstaller into a Windows Python environment with Tkinter, then run:

```powershell
python -m PyInstaller --noconfirm --windowed --name VectorBench --paths src src/vectorbench/desktop.py
Compress-Archive -Path dist/VectorBench -DestinationPath dist/VectorBench-0.1.2-win64.zip -Force
```
