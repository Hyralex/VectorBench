# VectorBench

A standalone SimConnect test server for flight simulation applications.

**Development status:** Phase 3 repeatable ATC exercises (v0.3.0). Includes the synthetic KPAE airport pack, scripted exercises and bidirectional radio controls. Nearby traffic lists remain empty. See [specification](SPECIFICATION.md).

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

## KPAE exercises (offline)

Open **KPAE / Exercises** in the desktop panel. The runway-up diagram uses the same synthetic airport data that the server provides to LocalTC, including runway 16R/34L, field elevation 606 ft, parking, taxiway A and hold-short points A1–A3. It is a fictional test layout for simulator testing. Click the diagram to place the aircraft on the ground, stationary with the parking brake set. The frequency buttons tune COM1 immediately. The aircraft panel accepts manual COM1, COM2 and squawk edits through Apply, and the live radio readout displays commands received from LocalTC and resulting state. LocalTC may tune either COM, select transmit radio, set squawk and transponder mode, and turn IDENT on or off.

Use a dedicated LocalTC test profile with explicit MSFS selection, built-in SimConnect, recording and generated traffic disabled, and a clean airport cache so LocalTC obtains the synthetic KPAE facilities. Load an exercise while held, start a fresh LocalTC session, and wait until LocalTC identifies KPAE. Press **Run** in either window. The exercise advances at real time to allow LocalTC's phase detection dwell periods. Hold pauses the aircraft and script without interrupting telemetry. Radio commands remain available during the script. Manual control, placing the aircraft, or applying a non-radio edit exits the exercise. Reset aircraft restores the loaded exercise's initial conditions. Restart LocalTC before repeating.

| Exercise | Starting COM1 | Expected LocalTC phases | Duration |
| --- | --- | --- | --- |
| Parked to hold short | 121.800 (Ground) | PARKED → TAXI_OUT → RUNWAY_HOLD | 70 s |
| Five-mile final to landing | 120.200 (Tower) | APPROACH → LANDING → TAXI_IN | 270 s |
| Go-around | 120.200 (Tower) | APPROACH → LANDING → DEPARTURE | 235 s |

The final and go-around start on the 34L centreline five nautical miles from the threshold, at 1,600 ft AGL. The final exercise descends and rolls out; the go-around starts climbing at 200 ft AGL. The taxi exercise starts at PARKING 1 and stops at A1, clear of the runway. Follow LocalTC's phase and radio events during these exercises. The ATC dialogue depends on the session and configuration.

## Test

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

No third-party runtime dependencies are required. Traffic simulation and general-purpose scenario replay are planned for Phase 4.

## LocalTC compatibility

The optional `tests/check_localtc.py` script uses LocalTC's own live bridge and TCP client on an isolated port. Run it with LocalTC's Python environment and its development source directory on PYTHONPATH. The check verifies aircraft identity and changes to coordinates, altitude, heading, speed, COM1 and squawk, then verifies held telemetry, reset and reconnect. Pass `--hold-seconds 60` for an extended check. With MSFS and other SimConnect clients closed and port 500 free, pass `--default-discovery` to exercise the built-in client's endpoint discovery.

The additional `tests/check_phase3_localtc.py` check uses the same real TCP bridge to request airport facilities and sends LocalTC COM1 tuning, squawk and mode commands, then samples each exercise through the bridge with an accelerated exercise clock. It feeds the actual LocalTC phase tracker exercise timestamps, tests the expected phases twice from fresh connections, and verifies radio readback independently of ATC dialogue. Both checks use an isolated port and run without starting the LocalTC desktop application or MSFS.

## Build a Windows ZIP

Install PyInstaller into a Windows Python environment with Tkinter, then run:

```powershell
python -m PyInstaller --noconfirm --distpath dist/v0.3.0 --workpath build/v0.3.0 VectorBench.spec
Copy-Item README.md,SPECIFICATION.md,LICENSE -Destination dist/v0.3.0/VectorBench
Compress-Archive -Path dist/v0.3.0/VectorBench -DestinationPath dist/VectorBench-0.3.0-win64.zip -Force
```
