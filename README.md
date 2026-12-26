# VectorBench 0.9.4

A standalone SimConnect test simulator with a single world map, manual taxi controls and synthetic guided flight. Runs without MSFS or LocalTC.

## Run

Extract the portable ZIP and launch VectorBench.exe, or run from source with Python 3.12+ and Tkinter:

```powershell
$env:PYTHONPATH = "src"
python -m vectorbench --gui
```

Close MSFS before launching. For LocalTC testing, select its MSFS simulator and built-in connection. VectorBench serves SimConnect on loopback port 500 by default.

## One map

The OpenStreetMap background and airport overlays share geographical coordinates. Drag to pan, scroll to zoom from world view down to taxi detail, and use Follow to centre on your aircraft. Airport names and ICAO codes are searchable in the top bar. Double-click an airport or right-click and choose Select airport / place aircraft. Cached airports open immediately. Missing airport layouts download in the background.

While on the ground, double-click near pavement at the current airport to reposition. Selecting another airport places the aircraft at a stand. During flight, selecting an airport downloads its layout if needed and centres the map on it while the aircraft continues flying. Approaching the selected airport changes local airport geometry and field elevation while retaining aircraft and radio state.

## Controls

The fixed-width right-hand Flight panel always shows the live aircraft instruments. The flight selectors unlock on the runway, while the Forward, Left and Right buttons are available on the ground. Use Setup for aircraft identity, radios, model settings and direct state edits while held. Gear, Engine and Parking Brake are live controls in the Flight panel. The parking brake holds the aircraft until released. Engine shutdown is available on the ground. The model settings include maximum bank (25° default), maximum speed (300 kt default), flight speed rate (2 kt/s default) and takeoff acceleration (12 kt/s default). They are saved when Apply is pressed.

- **Ground** — hold W / Up to accelerate, A / Left and D / Right to steer. Release forward to brake. Taxi speed is capped at 30 kt and the heading indicator follows each ground turn. The optional Challenge button displays a checkpoint route.
- **Runway** — controls become flight levers automatically on entering a runway. The selected heading initially aligns with the nearer runway direction. Select speed and positive vertical speed. The generic simulated takeoff roll accelerates until 110 kt, and the aircraft lifts off when positive VS is selected. Stop brings speed to zero. Selecting a low speed and heading allows steering off the runway.
- **Flight** — the same aircraft continues into guided flight. Select speed and VS with the levers, heading and altitude with the number controls. Enter commits typed heading or altitude. Level arrests vertical motion. Descending to field elevation causes touchdown and braking, and the ground controls return when clear of the runway.
- **Sim** selects 0.5×, 1×, 2×, 4× or 8× simulation speed. All movement, roll, turn and altitude changes advance at that rate. The instrument VS is feet per simulated minute. The status bar shows measured climb rate and turning per real-time minute and second, respectively, so a 1,200 ft/min selection at 4× produces 4,800 ft of altitude change per real minute. SimConnect exposes the selected simulation rate separately. **Hold / Resume** freezes and resumes simulation time. Restart returns to the selected current airport's starting stand.
- COM1 can be selected in the radio list or changed by LocalTC. Radio and transponder state remain with the aircraft through taxi, takeoff and landing.

The aircraft model is generic and synthetic. Flat local terrain, approximate magnetic variation, no wind or stall model, and a fixed takeoff threshold make this suitable for ATC testing and simulation only.

## Airport data

The bundled worldwide index uses [OurAirports](https://ourairports.com/data/). Auckland and Kaitaia are bundled as offline starter layouts. Taxiway, parking and holding geometry is downloaded from [OpenStreetMap](https://www.openstreetmap.org/copyright) under the Open Database Licence. VectorBench caches downloaded airports in `%LOCALAPPDATA%/VectorBench/airport-layouts.sqlite`. No LocalTC cache is needed. Coverage varies by location and mapped widths and parking connectors may be approximate. See SOURCES.md for licensing.

VectorBench supplies airport facilities through SimConnect for its downloaded airports. The flight map uses visible OpenStreetMap tiles with a local tile cache.

## Checks and packaging

```powershell
$env:PYTHONPATH = "src"
$env:VECTORBENCH_TEST_TK = "1"
python -m unittest discover -s tests
python tests/check_unified_desktop.py
python -m PyInstaller --noconfirm --distpath dist/v0.9.4 --workpath build/v0.9.4 VectorBench.spec
```

With LocalTC's development runtime on PYTHONPATH, `tests/check_unified_localtc.py` exercises the real TCP bridge through taxi, runway entry and airborne telemetry. The existing headless scenario runner remains accessible via `python -m vectorbench --scenario guided.json --report result.json`.
