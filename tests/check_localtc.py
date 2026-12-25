"""Manual compatibility check using LocalTC's real bridge and TCP client."""

import asyncio
from dataclasses import replace

from localtc.config import LiveConfig
from localtc.sim_api import AircraftIdentity, OwnshipState
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.aircraft import Aircraft
from vectorbench.server import start_server


async def check():
    aircraft = Aircraft()
    server = await start_server(aircraft, 0)
    port = server.sockets[0].getsockname()[1]
    source = SimConnectSource(
        LiveConfig(connect_timeout_s=5, nearest_airport_interval_s=0),
        dll_factory=lambda: SimConnectWire([("tcp", ("127.0.0.1", port))]),
    )
    async with server:
        try:
            info = await source.start()
            print(info)
            identity = False
            initial = False
            async with asyncio.timeout(10):
                async for event in source.events():
                    if isinstance(event, AircraftIdentity):
                        assert event.atc_id == "N172VB"
                        identity = True
                    if isinstance(event, OwnshipState):
                        if event.alt_msl_ft == 2000:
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
                            print("PASS: LocalTC identity, position, altitude, heading, speed, radio and squawk")
                            return
        finally:
            await source.stop()


if __name__ == "__main__":
    asyncio.run(check())
