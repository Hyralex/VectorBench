# VectorBench

**Proposed specification v0.1 · Windows · LocalTC with the MSFS 2020 bridge**

VectorBench is a small desktop tool for testing LocalTC through its live SimConnect client. A tester can put an aircraft on final, change its altitude, tune the tower, and repeat the approach in seconds. The first usable release covers one aircraft and one LocalTC session on the same PC.

## First session

1. With MSFS closed, start VectorBench. Select a parked aircraft or a saved airborne position. Press **Start server**.
2. Start LocalTC with a dedicated test configuration using live mode, the built-in connection and explicit MSFS selection. Keep recording, account uploads and generated traffic off for the initial test.
3. Confirm **LocalTC connected** and the time of its last aircraft request. Change altitude or coordinates and press **Apply**. The aircraft stays where placed until **Run** is pressed.
4. Use **Hold** to freeze motion while keeping telemetry available. **Reset aircraft** restores the preset. Restart the LocalTC session when a test needs fresh ATC history.

## Integration decision

Implement a standalone server for the subset of SimConnect used by LocalTC. Keep the server independent of LocalTC imports and the MSFS SDK. Use the actual LocalTC development build as the compatibility test client.

LocalTC's Auto mode checks for a running simulator process. Explicit MSFS selection enters its bridge directly. The built-in client tries the Windows pipe, configured endpoints and finally TCP port 500 on loopback. Confirm this path in milestone 1 with these settings in an isolated test profile.

```toml
[live]
sim = "msfs"
connection = "builtin"
```

Bind exclusively to 127.0.0.1:500. Check for MSFS and conflicting endpoints before starting. Show the conflict and stop if another simulator could receive the session. Never change SimConnect.xml or take over an occupied port. Show a persistent **Simulated data** label and client name. Other local SimConnect clients may discover this endpoint, so close unrelated clients during tests. If discovery proves unreliable, evaluate an explicit endpoint override in LocalTC as a separate change.

## Technology

| Component | Choice | Reason |
| --- | --- | --- |
| Runtime | Python 3.12, 64-bit | Matches the team's Python workflow and supports a small standalone process |
| Protocol | Standard library asyncio streams and struct | Handles framed binary requests and periodic replies without a simulator runtime |
| Desktop | Tkinter and ttk | Native window, numeric controls and a simple runway diagram without a browser service |
| State | Dataclasses, monotonic clock, versioned JSON | Repeatable scenarios with editable presets |
| Verification and distribution | pytest and PyInstaller folder build | Automated tests and a portable Windows ZIP |

Run Tk on the main thread. The desktop implementation pumps Tk events alongside the asyncio network loop and simulation clock, so aircraft updates are serialized on one thread. A headless entry point runs the same engine for automated checks. Keep the packet codec, motion model and controls independent.

## Milestones and acceptance

### 1. Prove connectivity

**Deliverable** — Headless server, sample test profile, packet diagnostics and a compatibility checklist tied to the tested LocalTC commit.

- Implement protocol v6 framing, OPEN with an MSFS 2020-compatible identity, registration of data definitions, system event subscriptions and aircraft requests. Echo client IDs and respect field order, types, units and request periods.
- Supply a plausible aircraft identity, running state and coherent position, altitude, radio and aircraft values. Respond to empty nearby traffic and airport queries. Log unsupported operations once per session and flag missing required fields.
- Handle split and combined packets, reject malformed lengths, and clear subscriptions on disconnect.

**Pass** — With MSFS closed, LocalTC's live bridge receives the expected callsign and coordinates. A scripted change from 2,000 to 3,000 ft appears in LocalTC within two aircraft polls. Observe 60 seconds of continuous updates and reconnect after restarting LocalTC. Record the client-side evidence. A socket connection alone is insufficient.

### 2. Interactive aircraft panel — first usable release

**Deliverable** — Portable Windows ZIP, quick-start instructions and parked, climb and final presets.

- Provide latitude and longitude in decimal degrees, altitude MSL and field elevation in feet, true heading in degrees, groundspeed in knots and vertical speed in ft/min. Display AGL and ground status.
- Accept numeric edits as one transaction. Reject invalid coordinates, nonfinite numbers and below-ground altitude. Use a flat field, zero wind and zero magnetic variation for the first presets. Approximate IAS with groundspeed and indicated altitude with MSL. Label these assumptions.
- Advance along the selected heading using elapsed simulation time. Clamp descent at field elevation and zero vertical speed on touchdown. Add Run, Hold, Reset aircraft and 1×, 2×, 4× motion controls. Motion speed affects only the aircraft model. LocalTC keeps its own timers.
- Include callsign, COM1, squawk, parking brake, gear and flaps. Show connection status, last poll and unsupported requests.

**Pass** — At 1×, 120 kt and +600 ft/min for 60 simulated seconds produce 2 NM of travel and 600 ft of climb within 1%. Hold preserves position while LocalTC continues polling. Reset and manual relocation appear in LocalTC. Launch the ZIP on Windows without a separate Python installation.

### 3. Repeatable ATC exercises

**Deliverable** — One offline airport pack, a clickable runway diagram, two-way radio controls and three scripted exercises.

- Start with KPAE to match LocalTC's existing test examples. Supply airport list and facility replies with consistent elevation, runway ends, frequencies, parking and taxi links. Use synthetic test data labelled as such.
- Model COM1 tuning and transponder commands sent by LocalTC. Show the command and return the resulting state on the next poll.
- Provide parked-to-hold-short, five-mile final-to-landing and go-around exercises. Include starting frequency, expected phase transitions and reset instructions for each.

**Pass** — LocalTC identifies the airport and runway, an outbound tuning command changes the panel and subsequent telemetry, and each exercise reaches its expected phase twice from a fresh session. Check events and radio state independently of generated ATC wording.

### 4. Regression testing and traffic

**Deliverable** — Headless scenario runner, saved scenarios, one scripted traffic aircraft and timestamped pass/fail reports.

**Pass** — Replay the same timed inputs twice with a fixed clock and compare aircraft states. Confirm LocalTC sees traffic enter and leave range. Exercise a dropped connection and verify a clean new session with no stale subscriptions.

## Next features — VectorBench 0.9.4 onwards

The following milestones extend the existing unified desktop map and synthetic guided-flight model into a complete route-following flight test environment. The principal workflow is to import a SimBrief dispatch, depart manually, engage route tracking, monitor the aircraft's actual horizontal and vertical flight history, and capture an ILS approach at the destination. Manual ATC vectoring remains available throughout.

### 5. Complete flight trail on the map

**Deliverable** — A continuous, session-length aircraft track on the unified world map, from departure stand through arrival at the destination stand.

- Replace the rolling, short-duration display trail with a flight log containing simulated elapsed time, latitude, longitude and altitude MSL. Retain the complete log throughout taxi, takeoff, flight, landing and taxi-in, including airport changes and LocalTC reconnects.
- Sample from the shared simulation clock, independently of map redraws and simulation speed. Record meaningful movement and altitude changes, including a final point at stop or Hold. Keep displayed lines connected during ordinary aircraft motion; split the track at manual relocations so repositioning cannot create a false flight segment.
- Draw the entire flown track when visible at the current zoom level. Pan, zoom and Follow must preserve it. Use scale-dependent drawing simplification for long flights while retaining the underlying samples, and distinguish the actual trail from any planned route.
- Keep the log available after landing. Provide a deliberate Clear trail action and start a new log on Restart/new flight. A normal Hold/Resume must continue the existing log.

**Pass** — Complete a multi-airport simulated flight at 1× and 8×, with turns and multiple airport selections. Zoom out and see the flown path from origin to destination, zoom in and see taxi detail, and confirm no false connecting line after relocation. Hold and reconnect without losing or extending the track incorrectly. Restart begins a fresh log.

### 6. Altitude history and route profile

**Deliverable** — A Little Navmap-inspired two-dimensional altitude profile below the world map, using the same flight log as milestone 5.

- Plot actual altitude in feet MSL on the vertical axis and cumulative ground distance in nautical miles on the horizontal axis. Include taxi, climb, level flight, descent and landing. Show the current aircraft at the latest point, with live altitude and distance.
- Provide zoom/pan, fit-to-flight and automatic follow of the current point. Hover or select a historical sample to display distance, altitude and position and highlight its location on the map. Show the current aircraft location independently while inspecting history.
- Once a route is imported, optionally overlay its planned altitude profile using cumulative distances between resolved fixes with altitude data. Stop the overlay at a route gap.
- Show selected altitude and departure/destination field elevations where available. Use the existing synthetic terrain assumptions; genuine terrain clearance and terrain elevation profiles require a separate data source.

**Pass** — Fly a climb, level segment, descent and landing with known simulated times and altitude targets. The graph shows each segment, tracks the live aircraft marker, agrees with map samples and instruments, and preserves the entire flight at all simulation rates. Hold freezes distance and zooming and inspecting history does not interrupt flight.

### 7. SimBrief route import and map display

**Deliverable** — An independent Flight Plan panel with a SimBrief import workflow inspired by LocalTC, plus route visualization on the existing unified map.

- Accept a SimBrief username or numeric pilot ID and fetch the latest operational flight plan. Also support importing a saved SimBrief JSON plan for repeatable offline tests. Display origin, destination, planned runways, flight number/callsign, route text, cruise altitude and ordered navlog fixes with geographic coordinates, planned altitude and timing when supplied.
- Validate the complete import before replacing the active plan. Show actionable status for unavailable service, invalid credentials/identifier, missing dispatch, malformed data or missing coordinates. Preserve the previous route on failure. Keep network requests off the desktop event loop.
- Render airport endpoints, named waypoint markers and connecting legs distinct from the actual flown trail. Provide Fit route, show/hide route, a waypoint list and active/remaining leg highlighting when route tracking is engaged. Preserve the route through pan, zoom, airport layout changes and Hold/Resume.
- Use LocalTC's `src/localtc/flightplan.py` and `src/localtc/ui/static/atcmap.js` as implementation references for import fields and map presentation. Keep VectorBench standalone. Display route discontinuities and unresolved SID, STAR, approach or airway segments explicitly; only coordinate-resolved contiguous legs are eligible for automatic tracking. Use the dispatch's actual navlog fixes for geometry rather than inventing missing fixes.
- Importing or replacing a route is a planning action. Aircraft placement and automatic flight require separate explicit commands. Confirm replacement while route autopilot is engaged and revert to manual guidance before activating the new plan.

**Pass** — Import a valid SimBrief plan and a saved fixture, including several named fixes, cruise altitude and a destination runway. The map and list show the same ordered route and airport endpoints. A failed import leaves the existing plan and aircraft state intact. A plan with unresolved segments is visibly incomplete and cannot be flown automatically across those gaps.

### 8. Route-following autopilot (LNAV)

**Deliverable** — An explicit autopilot with lateral navigation (LNAV) that follows the imported route using the existing aircraft guidance and motion model.

- Provide AP engage/disengage, LNAV, heading select, direct-to-waypoint and resume-route controls. Show active and armed modes, current waypoint, desired track, bearing, distance and cross-track error. Route guidance must feed targets into the existing controller so actual motion obeys its speed, acceleration, bank and turn-rate limits.
- Allow selection of the intended starting leg, intercept it progressively from the aircraft's current position and sequence resolved waypoints in route order. Use speed- and bank-aware turn anticipation at fly-by fixes, honour fly-over fixes when identified, and prevent missed or skipped waypoints at higher simulation rates. Stop automatic sequencing at discontinuities or the final leg and announce the resulting heading mode.
- Maintain independent selected altitude/altitude hold, VS and speed targets. Provide an explicit planned-altitude mode when the route includes usable vertical targets, respecting the existing climb/descent limits and indicating unreachable restrictions. The default LNAV engagement leaves altitude and speed under the existing flight controls.
- Allow manual heading commands for ATC vectors, with explicit LNAV re-engagement; speed and altitude commands remain available. Disengage AP on reset, relocation, invalid route or ground contact. Engagement requires airborne, running-engine state and a valid leg. Hold freezes aircraft motion and waypoint sequencing.
- Keep the Aircraft state as the source for both instruments and SimConnect telemetry. Expose actual motion and mode state consistently, with supported SimConnect autopilot variables tested against LocalTC where relevant. Transfer control between modes without teleportation or abrupt heading changes.

**Pass** — From an offset position, engage LNAV on a several-waypoint route with varied leg lengths and turns, intercept and sequence all eligible waypoints, and remain within a documented cross-track tolerance on straight legs. Test heading override, direct-to, resume, final-leg completion and discontinuity handling. Repeat at 1× and 8× and compare equivalent simulated-time trajectories. Observe progressive flight through LocalTC's live connection.

### 9. ILS localizer approach and glideslope capture

**Deliverable** — An approach mode for a selected destination runway, supporting automatic localizer (LOC) and glideslope (GS) tracking with live approach indications.

- Add runway approach selection and a validated ILS facility model containing runway threshold/elevation, inbound course, localizer position and frequency, glideslope geometry/angle and threshold crossing height. Use verified facility data when available, and clearly label synthetic ILS facilities used for repeatable tests. A runway without usable ILS data must show APP unavailable.
- Provide NAV1 tuning, course selection, APP arm/disarm and independent armed/captured LOC and GS annunciations. Display lateral and vertical deviation, signal validity and distance to the runway. Draw the inbound approach course and descent path on the map and altitude profile.
- Capture the localizer from a suitable intercept, then capture the glideslope from below within the modeled signal envelope. Reject back-course, out-of-range and above-glideslope captures. Use existing heading/bank and vertical-speed response limits to track both beams gradually; speed remains selectable. Announce signal loss, unstable interception or exceeded guidance limits and fall back to an explicitly displayed manual guidance mode.
- Allow transfer from LNAV or manual heading/altitude guidance into APP. Support manual disconnect and a go-around using existing heading, altitude, speed and vertical-speed commands. Publish coherent aircraft motion and validated NAV/ILS/AP indications over the relevant SimConnect variables.
- Continue captured synthetic APP through a 3° descent, flare at 25 ft above the field, runway touchdown and automatic braking to a stop. Keep manual override available. Check alignment, gear and stopping distance on short final and command a go-around if the landing cannot be completed.

**Pass** — Fly from an offset approach entry to LOC capture, GS capture and stabilized descent toward the chosen threshold, using both map and altitude profile to verify tracking within documented deviations. Test incorrect frequency, unavailable facilities, interception from above, signal loss, manual disconnect and go-around. Repeat at 1× and 8×, then confirm equivalent aircraft position and altitude changes in LocalTC.

### Implementation order and verification

- Implement milestones 5 and 6 using a shared chronological flight history, then milestone 7 using a separate validated flight-plan model shared by map, profile and route guidance.
- Build LNAV on the existing `Guidance` controller in `guidance.py` and unified flight state in `unified.py`, then add APP as a distinct mode with localizer and glideslope capture. Keep one owner of motion and reuse the same simulation clock across all modes.
- Verify pure geometry, flight logging, route parsing and guidance with deterministic offline fixtures before desktop and end-to-end tests. Include long flights, simulation-rate equivalence, route changes, invalid inputs, manual overrides, reset/reconnect and mode transitions in the regression suite.
- Record desktop map/profile and instrument verification separately from the real LocalTC bridge check. The aircraft is a generic synthetic test model; the new automation is for simulator and ATC testing.

## Scope and evidence

The initial target is LocalTC's built-in client. Full aerodynamic simulation, global terrain, a general-purpose SimConnect implementation, SDK DLL compatibility and other clients require separate validation.

LocalTC development references, relative to its repository root:

- `src/localtc/sim_bridge/detect.py` — simulator selection
- `src/localtc/sim_bridge/wire.py` and `protocol.py` — discovery, packet layout and decoding
- `src/localtc/sim_bridge/simconnect_source.py` and `definitions.py` — requests and variables
- `tests/helpers/sim_fakes.py` and `tests/fixtures/simconnect_packets.txt` — example replies and client packets

These sources establish the proposed integration path. Milestone 1 is the first end-to-end verification.
