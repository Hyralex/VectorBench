"""Manual compatibility check using LocalTC's real bridge and TCP client."""

import argparse
import asyncio
import time
from dataclasses import replace

from localtc.config import LiveConfig
from localtc.sim_api import AircraftIdentity, OwnshipState
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.aircraft import Aircraft, MotionClock
from vectorbench.server import Diagnostics, start_server


async def check(hold_seconds=2, default_discovery=False):
    aircraft = Aircraft()
    initial_state = replace(aircraft)
    diagnostics = Diagnostics()
    server = await start_server(aircraft, 500 if default_discovery else 0, diagnostics)
    port = server.sockets[0].getsockname()[1]

    def make_source():
        return SimConnectSource(
            LiveConfig(connect_timeout_s=5, nearest_airport_interval_s=0),
            dll_factory=lambda: SimConnectWire(None if default_discovery else [("tcp", ("127.0.0.1", port))]),
        )

    source = make_source()
    async with server:
        try:
            info = await source.start()
            print(info)
            identity = False
            initial = False
            held_since = None
            last_poll = None
            resetting = False
            motion = MotionClock(aircraft)
            async with asyncio.timeout(hold_seconds + 10):
                async for event in source.events():
                    if isinstance(event, AircraftIdentity):
                        assert event.atc_id == "N172VB"
                        identity = True
                    if isinstance(event, OwnshipState):
                        if resetting and event.alt_msl_ft == 2000:
                            assert abs(event.lat - initial_state.latitude) < 0.000001
                            assert abs(event.lon - initial_state.longitude) < 0.000001
                            print("PASS: reset restored original position and altitude in LocalTC")
                            break
                        if event.alt_msl_ft == 2000 and not initial:
                            initial = True
                            aircraft.apply(replace(aircraft, altitude=3000, latitude=48,
                                                   longitude=-122.25, heading=45, speed=120,
                                                   com1=122.5, squawk="4321"))
                        if identity and initial and event.alt_msl_ft == 3000:
                            assert abs(event.lat - aircraft.latitude) < 0.000001
                            assert abs(event.lon - aircraft.longitude) < 0.000001
                            assert event.hdg_true == 45
                            assert event.gs_kt == 120
                            assert event.com1_mhz == 122.5
                            assert event.squawk == "4321"
                            if held_since is None:
                                print("PASS: LocalTC identity, position, altitude, heading, speed, radio and squawk")
                                held_since = time.monotonic()
                                last_poll = diagnostics.last_poll
                            motion.tick()
                            if time.monotonic() - held_since >= hold_seconds:
                                assert diagnostics.clients
                                assert diagnostics.last_poll > last_poll
                                print("PASS: held aircraft remained stationary while LocalTC continued polling")
                                aircraft.apply(initial_state)
                                resetting = True
        finally:
            await source.stop()
        source = make_source()
        try:
            await source.start()
            async with asyncio.timeout(10):
                async for event in source.events():
                    if isinstance(event, OwnshipState):
                        assert event.alt_msl_ft == initial_state.altitude
                        assert diagnostics.clients
                        print("PASS: fresh LocalTC connection received reset aircraft")
                        break
        finally:
            await source.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hold-seconds", type=float, default=2)
    parser.add_argument("--default-discovery", action="store_true", help="Use port 500; close MSFS and other local clients first")
    args = parser.parse_args()
    asyncio.run(check(args.hold_seconds, args.default_discovery))
