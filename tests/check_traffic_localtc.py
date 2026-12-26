"""Verify traffic crossing and automatic reconnect with LocalTC's development bridge."""

import asyncio
from dataclasses import replace

from localtc.config import LiveConfig
from localtc.sim_api import TrafficSnapshot
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.aircraft import Aircraft
from vectorbench.server import TRAFFIC_ID, start_server
from vectorbench.simulation import Simulation


async def check():
    own = Aircraft.preset("Parked")
    sim = Simulation(own)
    sim.set_traffic(True)
    diagnostics = sim.diagnostics
    target = diagnostics.traffic
    server = await start_server(own, 0, diagnostics)
    port = server.sockets[0].getsockname()[1]
    source = SimConnectSource(
        LiveConfig(connect_timeout_s=5, traffic_interval_s=0.2, traffic_radius_m=1000,
                   nearest_airport_interval_s=0, traffic_identity=True),
        dll_factory=lambda: SimConnectWire([("tcp", ("127.0.0.1", port))]),
    )
    events = source.events()

    async def snapshot():
        async for event in events:
            if isinstance(event, TrafficSnapshot):
                return event.targets
        raise RuntimeError("Bridge stopped before sending traffic")

    async with server:
        try:
            await source.start()
            async with asyncio.timeout(15):
                assert not await snapshot()
                sim.advance(120)
                while not (targets := await snapshot()):
                    pass
                other, = targets
                assert other.object_id == TRAFFIC_ID and other.atc_id == target.callsign
                assert other.gs_kt == 120 and other.alt_ft == own.altitude + 1000 and other.gear == 0
                assert abs(other.lat - target.latitude) < 1e-6
                assert abs(other.lon - target.longitude) < 1e-6
                sim.advance(120)
                while await snapshot():
                    pass
                print("PASS: LocalTC saw traffic enter and leave a 1 km search radius")

                # Drop only the isolated test socket and let the bridge reconnect itself.
                old, = server.sessions.values()
                old.writer.transport.abort()
                diagnostics.traffic = replace(target, latitude=own.latitude, longitude=own.longitude, callsign="N211VB")
                while not (targets := await snapshot()):
                    pass
                new, = server.sessions.values()
                assert new is not old and new.definitions is not old.definitions
                assert len(diagnostics.clients) == 1
                # The bridge re-requests its normal identity and aircraft subscriptions.
                assert new.subscriptions.keys() == old.subscriptions.keys()
                assert all(sub is not old.subscriptions[key] for key, sub in new.subscriptions.items())
                assert [item.atc_id for item in targets] == ["N211VB"]
                print("PASS: LocalTC automatically reconnected with fresh traffic")
        finally:
            await source.stop()


if __name__ == "__main__":
    asyncio.run(check())
