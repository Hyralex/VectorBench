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

## Scope and evidence

The initial target is LocalTC's built-in client. Full aerodynamic simulation, global terrain, a general-purpose SimConnect implementation, SDK DLL compatibility and other clients require separate validation.

LocalTC development references, relative to its repository root:

- `src/localtc/sim_bridge/detect.py` — simulator selection
- `src/localtc/sim_bridge/wire.py` and `protocol.py` — discovery, packet layout and decoding
- `src/localtc/sim_bridge/simconnect_source.py` and `definitions.py` — requests and variables
- `tests/helpers/sim_fakes.py` and `tests/fixtures/simconnect_packets.txt` — example replies and client packets

These sources establish the proposed integration path. Milestone 1 is the first end-to-end verification.
