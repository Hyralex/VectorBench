import asyncio
import struct
import unittest

from vectorbench.aircraft import Aircraft
from vectorbench.server import start_server


def packet(call, body):
    return struct.pack("<4I", 16 + len(body), 6, 0xF0000000 | call, 1) + body


async def receive(reader):
    size, _, kind = struct.unpack("<3I", await reader.readexactly(12))
    return kind, await reader.readexactly(size - 12)


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_handshake_and_changing_altitude(self):
        aircraft = Aircraft()
        server = await start_server(aircraft, 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                opening = packet(1, b"Test")
                writer.write(opening[:5])
                await writer.drain()
                writer.write(opening[5:])
                self.assertEqual((await receive(reader))[0], 2)
                definition = struct.pack("<I256s256sIfI", 1, b"PLANE ALTITUDE", b"feet", 4, 0, 0)
                request = packet(14, struct.pack("<8I", 8, 1, 0, 1, 0, 0, 0, 0))
                writer.write(packet(12, definition) + request)
                kind, body = await receive(reader)
                self.assertEqual(kind, 8)
                self.assertEqual(struct.unpack_from("<d", body, 28)[0], 2000)
                aircraft.altitude = 3000
                writer.write(request)
                _, body = await receive(reader)
                self.assertEqual(struct.unpack_from("<d", body, 28)[0], 3000)
            finally:
                writer.close()
                await writer.wait_closed()
