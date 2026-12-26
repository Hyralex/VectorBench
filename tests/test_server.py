import asyncio
import struct
import unittest

from vectorbench.aircraft import Aircraft
from vectorbench.server import Diagnostics, start_server


def packet(call, body):
    return struct.pack("<4I", 16 + len(body), 6, 0xF0000000 | call, 1) + body


async def receive(reader):
    size, _, kind = struct.unpack("<3I", await reader.readexactly(12))
    return kind, await reader.readexactly(size - 12)


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_simulation_rate_readback(self):
        diagnostics=Diagnostics(simulation_rate=4.)
        async with await start_server(Aircraft(),0,diagnostics) as server:
            reader,writer=await asyncio.open_connection("127.0.0.1",server.sockets[0].getsockname()[1])
            try:
                writer.write(packet(12,struct.pack("<I256s256sIfI",1,b"SIMULATION RATE",b"",4,0,0)))
                request=packet(14,struct.pack("<8I",8,1,0,1,0,0,0,0))
                for rate in (4.,.5,8.):
                    diagnostics.simulation_rate=rate
                    writer.write(request)
                    await writer.drain()
                    kind,body=await receive(reader)
                    self.assertEqual(kind,8)
                    self.assertEqual(struct.unpack_from("<d",body,28)[0],rate)
            finally:
                writer.close()
                await writer.wait_closed()

    async def test_shutdown_disconnects_active_and_unopened_clients(self):
        diagnostics = Diagnostics()
        server = await start_server(Aircraft(), 0, diagnostics)
        port = server.sockets[0].getsockname()[1]
        clients = []
        try:
            async with asyncio.timeout(3):
                async with server:
                    for name in (b"First", b"Second"):
                        reader, writer = await asyncio.open_connection("127.0.0.1", port)
                        clients.append((reader, writer))
                        writer.write(packet(1, name))
                        self.assertEqual((await receive(reader))[0], 2)
                        definition = struct.pack("<I256s256sIfI", 1, b"PLANE ALTITUDE", b"feet", 4, 0, 0)
                        request = packet(14, struct.pack("<8I", 8, 1, 0, 4, 0, 0, 0, 0))
                        writer.write(packet(12, definition) + request)
                        self.assertEqual((await receive(reader))[0], 8)

                    reader, writer = await asyncio.open_connection("127.0.0.1", port)
                    clients.append((reader, writer))
                    writer.write(packet(1, b"Incomplete")[:5])
                    await writer.drain()
                    self.assertEqual(len(diagnostics.clients), 2)

                for reader, _ in clients[:2]:
                    self.assertEqual(await receive(reader), (3, b""))
                    self.assertEqual(await reader.read(), b"")
                self.assertEqual(await clients[2][0].read(), b"")
                self.assertEqual(diagnostics.clients, {})
                self.assertEqual(server.sessions, {})
                self.assertFalse(server.sockets)
        finally:
            for _, writer in clients:
                writer.close()
                await writer.wait_closed()
        restarted = await start_server(Aircraft(), port)
        async with restarted:
            self.assertEqual(restarted.sockets[0].getsockname()[1], port)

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
