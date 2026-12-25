"""Subset of the SimConnect v6 TCP protocol used by LocalTC."""

import asyncio
import logging
import struct
import time
from collections import defaultdict
from dataclasses import dataclass, field

from .aircraft import Aircraft

LOG = logging.getLogger(__name__)
FORMATS = {1: "i", 2: "q", 3: "f", 4: "d", 5: "8s", 6: "32s",
           7: "64s", 8: "128s", 9: "256s", 10: "260s"}


def reply(kind: int, body: bytes) -> bytes:
    return struct.pack("<III", 12 + len(body), 1, kind) + body


def decode_string(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", errors="replace")


@dataclass
class Subscription:
    definition: int
    object_id: int
    period: int
    changed: bool
    last: bytes | None = None


@dataclass
class Diagnostics:
    clients: dict[int, str] = field(default_factory=dict)
    last_poll: float | None = None
    defaults: set[str] = field(default_factory=set)
    unsupported: set[str] = field(default_factory=set)


class Session:
    def __init__(self, aircraft: Aircraft, writer: asyncio.StreamWriter, diagnostics: Diagnostics):
        self.aircraft = aircraft
        self.writer = writer
        self.definitions = defaultdict(list)
        self.subscriptions: dict[int, Subscription] = {}
        self.warned = set()
        self.diagnostics = diagnostics

    def warn(self, message: str) -> None:
        if message not in self.warned:
            self.warned.add(message)
            LOG.warning(message)

    def send(self, kind: int, body: bytes) -> None:
        self.writer.write(reply(kind, body))

    def disconnect(self) -> None:
        if self.writer.is_closing():
            return
        try:
            if id(self) in self.diagnostics.clients:
                self.send(3, b"")  # SIMCONNECT_RECV_ID_QUIT
        except ConnectionError:
            pass
        finally:
            self.writer.close()

    def data(self, request: int, sub: Subscription) -> None:
        fields = self.definitions[sub.definition]
        values = self.aircraft.values()
        payload = bytearray()
        for name, datatype in fields:
            fmt = FORMATS[datatype]
            if name not in values:
                self.diagnostics.defaults.add(name)
                if name not in self.warned:
                    LOG.debug("Synthetic default for %s", name)
                    self.warned.add(name)
            value = values.get(name, "" if fmt.endswith("s") else 0)
            if fmt.endswith("s"):
                value = str(value).encode()
            elif fmt in ("i", "q"):
                value = int(value)
            payload.extend(struct.pack("<" + fmt, value))
        if sub.changed and payload == sub.last:
            return
        sub.last = bytes(payload)
        header = struct.pack("<7I", request, sub.object_id, sub.definition, 0, 1, 1, len(fields))
        self.send(8, header + payload)

    def handle(self, call: int, body: bytes) -> None:
        if call == 1:
            name = decode_string(body[:256])
            if not self.diagnostics.clients:
                self.diagnostics.last_poll = None
            self.diagnostics.clients[id(self)] = name
            LOG.info("Simulated connection from %s", name)
            self.send(2, struct.pack("<256s10I", b"KittyHawk", 11, 0, 0, 0, 11, 0, 0, 0, 0, 0))
        elif call == 12:
            definition = struct.unpack_from("<I", body)[0]
            name = decode_string(body[4:260])
            datatype = struct.unpack_from("<I", body, 516)[0]
            if datatype not in FORMATS:
                raise ValueError(f"Unsupported datatype {datatype}")
            self.definitions[definition].append((name, datatype))
        elif call == 13:
            definition = struct.unpack("<I", body)[0]
            self.definitions.pop(definition, None)
            self.subscriptions = {key: sub for key, sub in self.subscriptions.items()
                                  if sub.definition != definition}
        elif call == 14:
            request, definition, object_id, period, flags, origin, interval, limit = struct.unpack("<8I", body)
            self.diagnostics.last_poll = time.monotonic()
            self.subscriptions.pop(request, None)
            if period == 0:
                self.subscriptions.pop(request, None)
                return
            if object_id != 0 or flags & 2 or origin or interval or limit:
                self.diagnostics.unsupported.add("Object request options")
                self.warn("Unsupported object request options")
                return
            sub = Subscription(definition, object_id, period, bool(flags & 1))
            self.data(request, sub)
            if period != 1:
                self.subscriptions[request] = sub
        elif call == 23:
            event = struct.unpack_from("<I", body)[0]
            if decode_string(body[4:]).lower() == "simstart":
                self.send(4, struct.pack("<3I", 0, event, 0))
        elif call == 15:
            request, definition, _, _ = struct.unpack("<4I", body)
            self.send(9, struct.pack("<7I", request, 0, definition, 0, 0, 0, 0))
        elif call == 0x49:
            _, request = struct.unpack("<2I", body)
            self.send(18, struct.pack("<4I", request, 0, 0, 1))
        elif call == 0x46:
            _, request = struct.unpack_from("<2I", body)
            self.send(29, struct.pack("<I", request))
        elif call not in (4, 6, 7, 9, 0x45):
            self.diagnostics.unsupported.add(f"0x{call:02x}")
            self.warn(f"Unsupported call 0x{call:02x}")

    async def periodic(self) -> None:
        while True:
            await asyncio.sleep(1)
            if self.writer.is_closing():
                return
            for request, sub in self.subscriptions.items():
                self.data(request, sub)
            await self.writer.drain()


async def serve_client(reader: asyncio.StreamReader, session: Session) -> None:
    writer = session.writer
    periodic = asyncio.create_task(session.periodic())
    try:
        while not writer.is_closing():
            header = await reader.readexactly(16)
            size, version, call, _ = struct.unpack("<4I", header)
            if not 16 <= size <= 1 << 20 or version != 6 or call >> 28 != 15:
                raise ValueError("Invalid SimConnect header")
            body = await reader.readexactly(size - 16)
            if writer.is_closing():
                break
            session.handle(call & 0x0FFFFFFF, body)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    except (ValueError, struct.error) as exc:
        LOG.warning("Invalid client request: %s", exc)
    finally:
        session.diagnostics.clients.pop(id(session), None)
        periodic.cancel()
        await asyncio.gather(periodic, return_exceptions=True)
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass


class AircraftServer:
    """Own the listener and every client for the lifetime of the server context."""

    def __init__(self, aircraft: Aircraft, diagnostics: Diagnostics):
        self.aircraft = aircraft
        self.diagnostics = diagnostics
        self.listener: asyncio.Server
        self.sessions: dict[asyncio.Task, Session] = {}
        self.closing = False

    @property
    def sockets(self):
        return self.listener.sockets

    def connect(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.closing:
            writer.transport.abort()
            return
        session = Session(self.aircraft, writer, self.diagnostics)
        task = asyncio.create_task(serve_client(reader, session))
        self.sessions[task] = session
        task.add_done_callback(self.client_done)

    def client_done(self, task: asyncio.Task) -> None:
        self.sessions.pop(task, None)
        if not task.cancelled() and (error := task.exception()) is not None:
            LOG.error("Client handler failed", exc_info=error)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        self.closing = True
        self.listener.close()
        sessions = self.sessions.copy()
        for task, session in sessions.items():
            session.disconnect()
            task.cancel()
        if sessions:
            _, pending = await asyncio.wait(sessions, timeout=2)
            for task in pending:
                sessions[task].writer.transport.abort()
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        await self.listener.wait_closed()


async def start_server(aircraft: Aircraft, port: int = 500, diagnostics: Diagnostics | None = None) -> AircraftServer:
    server = AircraftServer(aircraft, diagnostics or Diagnostics())
    server.listener = await asyncio.start_server(server.connect, "127.0.0.1", port)
    return server
