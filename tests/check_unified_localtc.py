"""Verify a continuous taxi-to-flight session through LocalTC's real bridge."""
import asyncio
from localtc.config import LiveConfig
from localtc.sim_api import OwnshipState, SetComFrequency
from localtc.sim_bridge.simconnect_source import SimConnectSource
from localtc.sim_bridge.wire import SimConnectWire
from vectorbench.openairports import AirportDB
from vectorbench.taxi import bearing
from vectorbench.unified import UnifiedFlight
from vectorbench.server import Diagnostics, start_server

async def main():
    layout=AirportDB(cache="data/starter.sqlite").cached()["NZAA"]
    model=UnifiedFlight(layout)
    aircraft=model.aircraft
    async with await start_server(aircraft,0,Diagnostics(ground=aircraft)) as server:
        port=server.sockets[0].getsockname()[1]
        source=SimConnectSource(LiveConfig(ownship_hz=20,connect_timeout_s=5),
            dll_factory=lambda:SimConnectWire([("tcp",("127.0.0.1",port))]))
        events=source.events()
        async def sample(predicate):
            async for event in events:
                if isinstance(event,OwnshipState) and predicate(event):
                    return event
        try:
            async with asyncio.timeout(15):
                await source.start()
                initial=await sample(lambda e:e.on_ground and e.parking_brake)
                model.set_configuration("gear_down",False)
                model.set_configuration("engine_running",False)
                model.set_configuration("parking_brake",True)
                await sample(lambda e:not e.gear_down and not e.engine_running and e.parking_brake)
                model.set_configuration("gear_down",True)
                model.set_configuration("engine_running",True)
                model.set_configuration("parking_brake",False)
                await sample(lambda e:e.gear_down and e.engine_running and not e.parking_brake)
                await source.send(SetComFrequency(hz=122500000))
                model.advance(3,True)
                taxi=await sample(lambda e:e.on_ground and e.gs_kt>1 and e.com1_mhz==122.5)
                p,q,*_=layout.runways[0]
                model.reposition(p[0]*.9+q[0]*.1,p[1]*.9+q[1]*.1,30)
                await sample(lambda e:e.on_ground and e.on_runway)
                model.select("heading",bearing(p,q))
                model.select("speed",140)
                model.select("climb_rate",800)
                for _ in range(600):
                    model.advance(.1)
                    if model.mode=="Flight":break
                model.advance(5)
                flight=await sample(lambda e:not e.on_ground and e.alt_agl_ft>10)
                assert flight.com1_mhz==122.5 and model.aircraft is aircraft
                print(f"PASS LocalTC taxi {taxi.gs_kt} kt -> airborne {flight.alt_agl_ft} ft AGL, COM1 retained")
        finally:
            await source.stop()

if __name__=="__main__":
    asyncio.run(main())
