import argparse
import asyncio
import logging
import subprocess
import sys

from .aircraft import Aircraft
from .server import start_server


async def run(aircraft: Aircraft, port: int) -> None:
    server = await start_server(aircraft, port)
    logging.info("SIMULATED DATA — listening on 127.0.0.1:%d", port)
    async with server:
        loop = asyncio.get_running_loop()
        previous = loop.time()
        while True:
            await asyncio.sleep(0.1)
            now = loop.time()
            aircraft.advance(now - previous)
            previous = now


def main() -> None:
    parser = argparse.ArgumentParser(description="VectorBench SimConnect prototype")
    parser.add_argument("--port", type=int, default=500)
    parser.add_argument("--altitude", type=float, default=2000)
    parser.add_argument("--climb-rate", type=float, default=0)
    args = parser.parse_args()
    if sys.platform == "win32":
        processes = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"], text=True).lower()
        if '"flightsimulator.exe"' in processes or '"flightsimulator2024.exe"' in processes:
            parser.error("Close MSFS before launching VectorBench.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(run(Aircraft(altitude=args.altitude, climb_rate=args.climb_rate), args.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
