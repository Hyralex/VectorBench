import asyncio
import struct
import unittest

from vectorbench.aircraft import Aircraft
from vectorbench.airport import POINTS, ELEVATION, LAT, LON, coordinates, local_position
from vectorbench.exercises import EXERCISES, ExerciseClock
from vectorbench.server import Diagnostics, start_server
from test_server import packet, receive


class ExerciseTests(unittest.TestCase):
    def test_all_exercises_reset_and_preserve_client_radio_changes(self):
        for exercise in EXERCISES.values():
            with self.subTest(exercise=exercise.name):
                aircraft = Aircraft()
                clock = ExerciseClock(exercise, aircraft)
                start = exercise.state(0)
                self.assertEqual(aircraft, start)
                clock.advance(30)
                self.assertEqual(aircraft, start)
                aircraft.com1 = 122.5
                aircraft.squawk = "4321"
                clock.running = True
                clock.advance(exercise.waypoints[-1].seconds + 1)
                self.assertTrue(clock.complete)
                self.assertFalse(clock.running)
                self.assertEqual((aircraft.com1, aircraft.squawk), (122.5, "4321"))
                aircraft.validate()
                clock.reset()
                self.assertEqual(aircraft, start)

    def test_diagram_coordinates_round_trip(self):
        for along, right, _ in POINTS:
            actual = local_position(*coordinates(along, right))
            self.assertAlmostEqual(actual[0], along, places=6)
            self.assertAlmostEqual(actual[1], right, places=6)


class Phase3ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_airport_list_and_facilities(self):
        server = await start_server(Aircraft(), 0)
        async with server:
            reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])
            try:
                writer.write(packet(0x49, struct.pack("<2I", 0, 42)))
                kind, body = await receive(reader)
                self.assertEqual(kind, 18)
                self.assertEqual(struct.unpack_from("<4I", body), (42, 1, 0, 1))
                ident, region, lat, lon, alt = struct.unpack_from("<6s3sddd", body, 16)
                self.assertEqual(ident.rstrip(b"\0"), b"KPAE")
                self.assertEqual((lat, lon), (LAT, LON))
                self.assertAlmostEqual(alt / .3048, ELEVATION)
                lines = ["OPEN AIRPORT", "ICAO", "ALTITUDE", "OPEN RUNWAY", "HEADING", "PRIMARY_NUMBER",
                         "CLOSE RUNWAY", "CLOSE AIRPORT"]
                writer.write(b"".join(packet(0x45, struct.pack("<I256s", 2, line.encode())) for line in lines))
                writer.write(packet(0x46, struct.pack("<2I16s4s", 2, 43, b"KPAE", b"")))
                kind, body = await receive(reader)
                self.assertEqual(kind, 28)
                self.assertEqual(struct.unpack_from("<I", body), (43,))
                self.assertEqual(struct.unpack_from("<8sd", body, 28)[0].rstrip(b"\0"), b"KPAE")
                kind, body = await receive(reader)
                self.assertEqual(kind, 28)
                self.assertEqual(struct.unpack_from("<fi", body, 28), (160., 16))
                self.assertEqual(await receive(reader), (29, struct.pack("<I", 43)))
                writer.write(packet(0x46, struct.pack("<2I16s4s", 2, 44, b"KSEA", b"")))
                self.assertEqual(await receive(reader), (29, struct.pack("<I", 44)))
            finally:
                writer.close()
                await writer.wait_closed()

    async def test_radio_commands_are_transactional_and_visible_in_telemetry(self):
        aircraft = Aircraft()
        diagnostics = Diagnostics()
        server = await start_server(aircraft, 0, diagnostics)
        async with server:
            reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])
            try:
                for event, name, value in ((8, b"COM_RADIO_SET_HZ", 120200000),
                                           (9, b"XPNDR_SET", 0x4321),
                                           (10, b"COM_RADIO_SET_HZ", 999000000),
                                           (11, b"XPNDR_SET", 0x9999)):
                    writer.write(packet(4, struct.pack("<I256s", event, name)))
                    writer.write(packet(5, struct.pack("<5I", 0, event, value, 0, 0)))
                for name, datatype in ((b"COM ACTIVE FREQUENCY:1", 4), (b"TRANSPONDER CODE:1", 1)):
                    writer.write(packet(12, struct.pack("<I256s256sIfI", 5, name, b"", datatype, 0, 0)))
                writer.write(packet(14, struct.pack("<8I", 6, 5, 0, 1, 0, 0, 0, 0)))
                kind, body = await receive(reader)
                self.assertEqual(kind, 8)
                self.assertEqual(struct.unpack_from("<di", body, 28), (120.2, 0x4321))
                self.assertEqual(diagnostics.command_count, 2)
                self.assertIn("Rejected XPNDR_SET", diagnostics.last_command)
            finally:
                writer.close()
                await writer.wait_closed()

