import asyncio
import struct
import unittest
from dataclasses import replace

from test_server import packet, receive
from vectorbench.aircraft import Aircraft
from vectorbench.airport import PACKS
from vectorbench.server import Diagnostics, TRAFFIC_ID, start_server


def definition(name, datatype):
    return packet(12, struct.pack("<I256s256sIfI", 7, name, b"", datatype, 0, 0))


class TrafficTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.own = Aircraft()
        self.diag = Diagnostics()
        server = await self.enterAsyncContext(await start_server(self.own, 0, self.diag))
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])
        self.addAsyncCleanup(self.writer.wait_closed)
        self.addCleanup(self.writer.close)

    async def exchange(self, request, kind):
        self.writer.write(request)
        actual, body = await asyncio.wait_for(receive(self.reader), 2)
        self.assertEqual(actual, kind)
        return body

    async def test_range_type_and_date_line(self):
        self.own.longitude = 179.999
        target = replace(self.own, longitude=-179.999, callsign="N321VB", altitude=3100)
        self.writer.write(definition(b"ATC ID", 6) + definition(b"PLANE ALTITUDE", 4))
        empty = struct.pack("<7I", 1, 0, 7, 0, 0, 0, 0)

        async def query(radius, kind):
            return await self.exchange(packet(15, struct.pack("<4I", 1, 7, radius, kind)), 9)

        self.assertEqual(await query(500, 2), empty)
        self.diag.traffic = target
        self.assertEqual(await query(50, 2), empty)
        self.assertEqual(await query(500, 4), empty)
        for kind in (1, 2):
            self.assertEqual(await query(500, kind),
                             struct.pack("<7I32sd", 1, TRAFFIC_ID, 7, 0, 1, 1, 2, b"N321VB", 3100))
        target.longitude = 179
        self.assertEqual(await query(500, 2), empty)

    async def test_pack_switch_and_facility_filter(self):
        self.writer.write(b"".join(packet(0x45, struct.pack("<I256s", 8, item))
                                  for item in (b"OPEN AIRPORT", b"ICAO", b"CLOSE AIRPORT")))
        for code, pack in PACKS.items():
            self.own.icao = code
            body = await self.exchange(packet(0x49, struct.pack("<2I", 0, 6)), 18)
            ident, region, lat, lon, alt = struct.unpack_from("<6s3sddd", body, 16)
            self.assertEqual(ident.rstrip(b"\0"), code.encode())
            self.assertEqual((lat, lon), (pack.lat, pack.lon))
            self.assertAlmostEqual(alt / 0.3048, pack.elevation)
            body = await self.exchange(packet(0x46, struct.pack("<2I16s4s", 8, 9, code.encode(), b"")), 28)
            self.assertEqual(body[28:].rstrip(b"\0"), code.encode())
            self.assertEqual(await receive(self.reader), (29, struct.pack("<I", 9)))
            missing = packet(0x46, struct.pack("<2I16s4s", 8, 10, b"XXXX", b""))
            self.assertEqual(await self.exchange(missing, 29), struct.pack("<I", 10))

    async def test_radio_selection_and_ident(self):
        for event, (name, value) in enumerate(((b"COM2_RADIO_SET_HZ", 123450000),
                                                (b"COM2_TRANSMIT_SELECT", 1),
                                                (b"XPNDR_IDENT_ON", 1))):
            self.writer.write(packet(4, struct.pack("<I256s", event, name)))
            self.writer.write(packet(0x44, struct.pack("<9I", 0, event, 0, 0, value, 0, 0, 0, 0)))
        self.writer.write(definition(b"COM ACTIVE FREQUENCY:2", 4))
        for field in (b"COM TRANSMIT:1", b"COM TRANSMIT:2", b"TRANSPONDER IDENT:1"):
            self.writer.write(definition(field, 1))
        poll = packet(14, struct.pack("<8I", 6, 7, 0, 1, 0, 0, 0, 0))
        self.assertEqual((await self.exchange(poll, 8))[28:], struct.pack("<d3i", 123.45, 0, 1, 1))
        self.assertEqual(self.diag.command_count, 3)

    async def test_history_and_atomic_transponder_transaction(self):
        self.writer.write(packet(0x4f, struct.pack("<I", 15)))
        self.writer.write(definition(b"TRANSPONDER STATE:1", 1) + definition(b"TRANSPONDER CODE:1", 1))
        self.writer.write(packet(16, struct.pack("<7I", 7, 0, 0, 1, 8, 3, 0x4312)))
        self.writer.write(packet(16, struct.pack("<7I", 7, 0, 0, 1, 8, 4, 0x4281)))
        poll = packet(14, struct.pack("<8I", 6, 7, 0, 1, 0, 0, 0, 0))
        self.assertEqual((await self.exchange(poll, 8))[28:], struct.pack("<2I", 3, 0x4312))
        self.assertEqual(self.diag.input_enumerations, 1)
        self.assertFalse(self.diag.unsupported)
        self.assertEqual([item[1] for item in self.diag.history], ["accepted", "rejected"])
        for i in range(300):
            self.diag.record(str(i))
        self.assertEqual(len(self.diag.history), 250)
        self.assertRegex(self.diag.history[0][0], r"^\d\d:\d\d:\d\d$")
        self.assertEqual(self.diag.history[-1][1:], ("state", "299"))
