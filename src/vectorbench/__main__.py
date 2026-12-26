import argparse
import asyncio
import logging
import json
from pathlib import Path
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
    parser = argparse.ArgumentParser(description="VectorBench SimConnect aircraft simulator")
    parser.add_argument("--port", type=int, default=500)
    parser.add_argument("--altitude", type=float, default=2000)
    parser.add_argument("--climb-rate", type=float, default=0)
    parser.add_argument("--gui", action="store_true", help="Open the interactive aircraft panel")
    parser.add_argument("--scenario", type=Path, help="Run two deterministic offline replays of a JSON scenario")
    parser.add_argument("--report", type=Path, help="Write the timestamped JSON result to this file")
    args = parser.parse_args()
    if args.scenario:
        from .scenarios import Scenario
        if args.gui or args.report and args.report.resolve() == args.scenario.resolve():
            parser.error("Use a distinct report path and omit --gui for offline replay")
        try:
            result = Scenario.read(args.scenario).report()
        except (ValueError, OSError, RecursionError) as error:
            parser.error(str(error))
        output = json.dumps(result, indent=2)
        if args.report:
            args.report.write_text(output + "\n", encoding="utf-8")
        print(output)
        raise SystemExit(0 if result["passed"] else 1)
    if args.report:
        parser.error("--report requires --scenario")
    aircraft = Aircraft(altitude=args.altitude, climb_rate=args.climb_rate)
    try:
        aircraft.validate()
    except ValueError as exc:
        parser.error(str(exc))
    if sys.platform == "win32":
        processes = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"], text=True,
                                            creationflags=subprocess.CREATE_NO_WINDOW).lower()
        if '"flightsimulator.exe"' in processes or '"flightsimulator2024.exe"' in processes:
            if args.gui:
                import tkinter as tk
                from tkinter import messagebox

                root = tk.Tk()
                root.withdraw()
                messagebox.showerror("VectorBench server", "Close MSFS before launching VectorBench.", parent=root)
                root.destroy()
                return
            parser.error("Close MSFS before launching VectorBench.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.gui:
            from .ui import run_panel
            asyncio.run(run_panel(aircraft, args.port))
        else:
            asyncio.run(run(aircraft, args.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
