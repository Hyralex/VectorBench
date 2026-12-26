# VectorBench 0.10.0 preview 3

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

The cyan aircraft trail retains the whole flight, including taxi and landing. The altitude profile below the map plots actual altitude against cumulative ground distance in nautical miles, including taxi. Stops and manual relocations add no distance. Scroll on the profile to zoom, drag to pan, and hover over a sample to highlight its map position. Fit shows the full distance travelled, Live follows the latest sample, and Clear trail clears both displays. Manual aircraft repositioning starts a separate trail segment. Restart starts a new flight log.

Click the altitude heading to collapse or reopen the graph. Right-click the map to fit the full flight trail or measure from a point. Move the mouse to preview distance and true bearing, click to pin the measurement and press Escape to clear it.

## Flight plans and approaches

1. Under **Flight plan**, enter a SimBrief username or pilot ID and choose **Fetch**, or open a saved SimBrief JSON dispatch. Use **Fit route** to see the full plan. The dashed magenta route follows the dispatch coordinates. The profile overlays estimated altitudes by cumulative leg distance from takeoff, up to the first gap in route coordinates.
2. Select the waypoint you want to fly toward. Once airborne, choose **LNAV** to intercept its inbound leg or **Direct** to fly there from your present position. Select speed and altitude separately. Tracking ends at a gap or the last fix. Change heading for vectors and press LNAV to resume the selected leg.
3. Select the arrival airport in the top bar while airborne. Choose the runway in **Flight** and press **APP** while inbound within 25 NM. Approach from below the glideslope. The synthetic localizer and 3° glideslope use runway geometry with a 50 ft threshold crossing height. APP selects 110 kt, lowers the gear and selects at least flaps 2 on glideslope capture. It flares at 25 ft, touches down and brakes to a stop. Take over for taxi.
4. Use **AP off** to return to heading control. Heading changes cancel automatic tracking, and manual vertical commands cancel APP.

For a quick approach test, choose **Setup → Final**, then a runway and 3, 5, 10 or 15 NM. The aircraft starts held, level at 110 kt and 100 ft below the synthetic glide path. Arm APP and press **Resume**.

If APP is still armed without glideslope capture at half a mile, or final checks at or below 200 ft detect poor alignment, unsafe clearance or insufficient stopping distance, the simulator commands a go-around toward 1,500 ft above the field. Select a new heading and altitude. These are generic VectorBench simulation settings.

**Save position** and **Load position** in Setup store aircraft state and radios in a JSON file. Loading requires the airport layout in the local cache. It returns the aircraft held with automation off, using current model limits. The flight plan and LocalTC session are separate from the saved position.

## Controls

The fixed-width right-hand Flight panel always shows the live aircraft instruments. The flight selectors unlock on the runway, while the Forward, Left and Right buttons are available on the ground. Use Setup for aircraft identity, radios, model settings and direct state edits while held. Gear, Engine and Parking Brake are live controls in the Flight panel. The parking brake holds the aircraft until released. Engine shutdown is available on the ground. The model settings include maximum bank (25° default), maximum speed (300 kt default), flight speed rate (2 kt/s default) and takeoff acceleration (12 kt/s default). They are saved when Apply is pressed.

- **Ground** — hold W / Up to accelerate, A / Left and D / Right to steer. Release forward to brake. Taxi speed is capped at 30 kt and the heading indicator follows each ground turn.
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
python -m PyInstaller --distpath dist/v0.10.0-preview3 --workpath build/v0.10.0-preview3 VectorBench.spec
```

With LocalTC's development runtime on PYTHONPATH, `tests/check_unified_localtc.py` exercises the real TCP bridge through taxi, runway entry and airborne telemetry. The existing headless scenario runner remains accessible via `python -m vectorbench --scenario guided.json --report result.json`.
