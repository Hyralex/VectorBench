"""Check guided flight through LocalTC's TCP bridge, using a controlled simulation clock."""

import argparse
import asyncio
import time
from dataclasses import replace

from localtc.config import LiveConfig
from localtc.sim_api import OwnshipState, SetComFrequency
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire

from vectorbench.aircraft import Aircraft
from vectorbench.server import start_server
from vectorbench.simulation import Simulation


def actual(event):
    return (event.lat, event.lon, event.hdg_true, event.alt_msl_ft, event.ias_kt, event.gs_kt, event.vs_fpm)


async def check(hold_seconds=1):
    now = 0.
    aircraft = Aircraft.preset("Cruise")
    sim = Simulation(aircraft, clock=lambda: now)
    server = await start_server(aircraft, 0, sim.diagnostics)
    port = server.sockets[0].getsockname()[1]
    source = SimConnectSource(
        LiveConfig(connect_timeout_s=5, ownship_hz=20, nearest_airport_interval_s=0, traffic_interval_s=0),
        dll_factory=lambda: SimConnectWire([("tcp", ("127.0.0.1", port))]),
    )
    events = source.events()

    async def readback():
        # The bridge rounds coordinates to six places, VS to integer and the rest to tenths.
        a = aircraft
        expected = (round(a.latitude, 6), round(a.longitude, 6), round(a.heading, 1), round(a.altitude, 1),
                    round(a.speed, 1), round(a.speed, 1), round(a.climb_rate))
        async for event in events:
            if isinstance(event, OwnshipState) and actual(event) == expected:
                return event
        raise RuntimeError("LocalTC stopped before reading the aircraft")

    async with server:
        try:
            await source.start()
            async with asyncio.timeout(15 + hold_seconds):
                sim.command("guided")
                for name, value in (("heading", 330), ("speed", 130), ("altitude", 5500), ("climb_rate", 800)):
                    sim.command(name, value)
                initial = await readback()
                assert actual(initial)[2:] == (270, 3500, 110, 110, 0)
                sim.toggle()
                now += 5
                sim.tick()
                turning = await readback()
                assert 270 < turning.hdg_true < 330 and 3500 < turning.alt_msl_ft < 5500
                assert turning.ias_kt == 120 and turning.vs_fpm == 800 and sim.guidance.bank > 0
                await source.send(SetComFrequency(hz=122500000))
                while (await readback()).com1_mhz != 122.5:
                    pass
                print("PASS: simultaneous turn, climb, acceleration and mid-turn COM1 update")

                sim.toggle()
                held = replace(aircraft)
                poll = sim.diagnostics.last_poll
                now += 60
                sim.tick()
                until = time.monotonic() + hold_seconds
                while time.monotonic() < until or sim.diagnostics.last_poll == poll:
                    sample = await readback()
                    assert actual(sample) == actual(turning) and sample.com1_mhz == 122.5
                assert aircraft == held and sim.diagnostics.last_poll > poll
                print(f"PASS: no drift across 60 clock seconds and {hold_seconds:g}s of live held telemetry")

                sim.toggle()
                now += 5
                sim.tick()
                fast = await readback()
                assert turning.hdg_true < fast.hdg_true < 330 and fast.ias_kt == 130
                now += 30
                sim.tick()
                climbing = await readback()
                assert climbing.hdg_true == 330 and fast.alt_msl_ft < climbing.alt_msl_ft < 5500
                assert climbing.vs_fpm == 800 and sim.guidance.bank == 0
                now += 120
                sim.tick()
                level = await readback()
                assert actual(level)[2:] == (330, 5500, 130, 130, 0)
                assert level.com1_mhz == 122.5
                print("PASS: LocalTC observed rollout and 330 deg / 5500 ft / 130 kt / 0 fpm capture")
        finally:
            await source.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hold-seconds", type=float, default=1, help="Real polling time during Hold")
    asyncio.run(check(parser.parse_args().hold_seconds))
