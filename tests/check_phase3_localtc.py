"""Phase 3 acceptance check against the LocalTC development bridge and phase tracker.

Exercise clock samples are accelerated while LocalTC receives each sample via TCP.
The phase tracker uses exercise timestamps so its normal dwell rules still apply.
"""

import asyncio
from msgspec.structs import replace

from localtc.atc_core.airport import AirportGeometry
from localtc.atc_core.phase import PhaseTracker
from localtc.config import LiveConfig
from localtc.sim_api import (AirportData, NearbyAirports, OwnshipState, RequestAirportData,
                             SendSimEvent, SetComFrequency, SetSimVar)
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.airport import ELEVATION
from vectorbench.exercises import EXERCISES, ExerciseClock
from vectorbench.server import Diagnostics, start_server


async def check_exercise(exercise, attempt):
    aircraft = exercise.state(0)
    diagnostics = Diagnostics()
    clock = ExerciseClock(exercise, aircraft)
    server = await start_server(aircraft, 0, diagnostics)
    port = server.sockets[0].getsockname()[1]
    source = SimConnectSource(
        LiveConfig(connect_timeout_s=5, ownship_hz=30, nearest_airport_interval_s=0.3),
        dll_factory=lambda: SimConnectWire([("tcp", ("127.0.0.1", port))]),
    )
    tracker = PhaseTracker(destination="KPAE")
    async with server:
        try:
            await source.start()
            await source.send(RequestAirportData(icao="KPAE"))
            events = source.events().__aiter__()
            airport = None
            nearby = False
            async with asyncio.timeout(15):
                while airport is None or not nearby:
                    event = await anext(events)
                    if isinstance(event, AirportData) and event.airport.icao == "KPAE":
                        airport = event.airport
                    if isinstance(event, NearbyAirports):
                        nearby = any(a.icao == "KPAE" for a in event.airports)
                geometry = AirportGeometry(airport)
                assert airport.elev_ft == ELEVATION
                assert {end.ident for end in geometry.ends} == {"16R", "34L"}
                assert len(geometry.hold_shorts) == 3 and airport.parking and airport.taxi_paths
                assert {f.mhz for f in airport.frequencies} >= {120.2, 121.8}
                tracker.handle(AirportData(t=0, airport=airport))
                await source.send(SetComFrequency(hz=122500000))
                await source.send(SendSimEvent(name="XPNDR_SET", value=0x4321))
                await source.send(SetSimVar(name="TRANSPONDER STATE:1", unit="Enum", value=1))
                while True:
                    event = await anext(events)
                    if isinstance(event, OwnshipState) and (event.com1_mhz, event.squawk, event.xpdr_mode) == (122.5, "4321", "standby"):
                        assert diagnostics.command_count == 3
                        assert aircraft.com1 == 122.5 and aircraft.squawk == "4321"
                        break
                clock.reset()

            phases = []
            clock.running = True
            async with asyncio.timeout(60):
                while True:
                    own = await anext(events)
                    if not isinstance(own, OwnshipState):
                        continue
                    if (abs(own.lat - aircraft.latitude) > 1e-6 or abs(own.lon - aircraft.longitude) > 1e-6
                            or abs(own.alt_msl_ft - aircraft.altitude) > 0.1 or own.gs_kt != aircraft.speed
                            or own.com1_mhz != exercise.frequency or own.squawk != aircraft.squawk):
                        continue
                    phase = tracker.handle(replace(own, t=clock.elapsed))
                    if phase:
                        phases.append(phase.phase)
                    if clock.complete:
                        break
                    clock.advance(2)
            assert tuple(phases) == exercise.expected, (exercise.name, phases)
            print(f"PASS {attempt}: {exercise.name} | {' -> '.join(phases)} | KPAE and radio readback", flush=True)
        finally:
            await source.stop()


async def main():
    for exercise in EXERCISES.values():
        for attempt in (1, 2):
            await check_exercise(exercise, attempt)


if __name__ == "__main__":
    asyncio.run(main())
