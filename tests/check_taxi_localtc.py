"""Read-only test with the real LocalTC bridge, ATC engine and cached geometry."""

import asyncio
from localtc.airports import AirportCache
from localtc.atc_core.engine import AtcEngine
from localtc.atc_core.service import AtcService
from localtc.bus import EventBus
from localtc.config import LiveConfig
from localtc.sim_api import AirportData, OwnshipState, SetComFrequency
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.aircraft import Aircraft
from vectorbench.server import Diagnostics, start_server
from vectorbench.taxidata import catalog, _directory
from vectorbench.taxi import Taxi


async def check(layout):
    taxi = Taxi(layout)
    a = taxi.aircraft
    diagnostics = Diagnostics(ground=a)
    server = await start_server(Aircraft(), 0, diagnostics)
    port = server.sockets[0].getsockname()[1]
    source = SimConnectSource(
        LiveConfig(connect_timeout_s=5, ownship_hz=20, nearest_airport_interval_s=.3, traffic_interval_s=0),
        dll_factory=lambda: SimConnectWire([("tcp", ("127.0.0.1", port))]),
    )
    cache = AirportCache(_directory())
    original = cache.path_for(layout.icao).read_bytes()
    bus = EventBus()
    engine = AtcEngine()
    service = AtcService(engine, bus, source, cache)
    events = source.events()

    async def sample(mhz=None):
        async for event in events:
            assert not isinstance(event, AirportData), "Should not replace the source cache"
            bus.publish(event)
            if not isinstance(event, OwnshipState):
                continue
            if mhz and event.com1_mhz != mhz:
                continue
            if (event.lat, event.lon, event.gs_kt, event.hdg_true) != (
                    round(a.latitude, 6), round(a.longitude, 6), round(a.speed, 1), round(a.heading, 1)):
                continue
            assert event.on_ground and event.parking_brake == a.parking_brake
            assert event.on_runway == bool(a.values()["ON ANY RUNWAY"])
            return event

    async with server:
        task = asyncio.create_task(service.run())
        try:
            async with asyncio.timeout(15):
                await source.start()
                while engine.geometry(layout.icao) is None:
                    await sample()
                assert len(engine.geometry(layout.icao).airport.taxi_paths) == len(cache.get(layout.icao).taxi_paths)
                taxi.advance(4, True, False, False)
                await sample()
                await source.send(SetComFrequency(hz=122500000))
                taxi.advance(1, True, True, False)
                await sample(122.5)
                taxi.advance(2, False, False, False)
                await sample()
                assert a.speed == 0
                if layout.runways:
                    start, end = layout.runways[0][:2]
                    assert taxi.reposition(*[(u+v)/2 for u,v in zip(start,end)])
                    assert (await sample()).on_runway
                assert original == cache.path_for(layout.icao).read_bytes()
                print("PASS", layout.icao, "ATC geometry, steering, brake, radio and runway telemetry")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await source.stop()


async def main():
    layouts = catalog()
    for code in ("NZAA", "NZKT"):
        await check(layouts[code])


if __name__ == "__main__":
    asyncio.run(main())
