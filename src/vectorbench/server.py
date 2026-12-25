"""Subset of the SimConnect v6 TCP protocol used by LocalTC."""

import asyncio
import logging
import struct
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace

from .aircraft import Aircraft
from .airport import airport_list, facility_data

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
    last_command: str = "None"
    command_count: int = 0


class Session:
    def __init__(self, aircraft: Aircraft, writer: asyncio.StreamWriter, diagnostics: Diagnostics):
        self.aircraft = aircraft
        self.writer = writer
        self.definitions = defaultdict(list)
        self.facility_definitions = defaultdict(list)
        self.client_events = {}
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

    def command(self, name, changes):
        try:
            self.aircraft.apply(replace(self.aircraft, **changes))
        except ValueError as exc:
            self.warn(f"Rejected {name}: {exc}")
            self.diagnostics.last_command = f"Rejected {name}: {exc}"
        else:
            self.diagnostics.last_command = f"{name}: {', '.join(f'{k}={v}' for k, v in changes.items())}"
            self.diagnostics.command_count += 1
            LOG.info(self.diagnostics.last_command)

    def transmit(self, object_id, event_id, data):
        name = self.client_events.get(event_id, f"event {event_id}")
        if object_id != 0:
            self.diagnostics.unsupported.add(name)
            return
        if name in ("COM_RADIO_SET_HZ", "COM2_RADIO_SET_HZ"):
            self.command(name, {"com1" if name == "COM_RADIO_SET_HZ" else "com2": data / 1e6})
        elif name == "XPNDR_SET":
            self.command(name, {"squawk": f"{data:04x}"})
        elif name in ("XPNDR_IDENT_ON", "XPNDR_IDENT_OFF"):
            self.command(name, {"xpdr_ident": name.endswith("ON")})
        elif name in ("COM1_TRANSMIT_SELECT", "COM2_TRANSMIT_SELECT"):
            self.command(name, {"tx_radio": int(name[3])})
        else:
            self.diagnostics.unsupported.add(name)
            self.warn(f"Unsupported event {name}")

    def set_data(self, body):
        definition, object_id, flags, count, size = struct.unpack_from("<5I", body)
        fields = self.definitions.get(definition, [])
        if object_id != 0 or flags or count != 1 or size != len(body) - 20 or not fields:
            self.diagnostics.unsupported.add("Set data options")
            return
        updates = {}
        offset = 20
        for name, datatype in fields:
            fmt = "<" + FORMATS[datatype]
            value, = struct.unpack_from(fmt, body, offset)
            offset += struct.calcsize(fmt)
            if name == "TRANSPONDER STATE:1" and isinstance(value, (int, float)) and value in range(6):
                updates["xpdr_mode"] = int(value)
            elif name == "TRANSPONDER CODE:1" and isinstance(value, (int, float)) and 0 <= value <= 0x7777 and value == int(value):
                updates["squawk"] = f"{int(value):04x}"
            else:
                self.diagnostics.unsupported.add(f"Set {name}")
                return
        if offset == len(body):
            self.command("Set data", updates)

    def handle(self, call: int, body: bytes) -> None:
        if call == 1:
            name = decode_string(body[:256])
            if not self.diagnostics.clients:
                self.diagnostics.last_poll = None
            self.diagnostics.clients[id(self)] = name
            LOG.info("Simulated connection from %s", name)
            self.send(2, struct.pack("<256s10I", b"KittyHawk", 11, 0, 0, 0, 11, 0, 0, 0, 0, 0))
        elif call == 4:
            event_id, = struct.unpack_from("<I", body)
            self.client_events[event_id] = decode_string(body[4:]).upper()
        elif call == 5:
            object_id, event_id, data, _, _ = struct.unpack("<5I", body)
            self.transmit(object_id, event_id, data)
        elif call == 0x44:
            object_id, event_id, _, _, data, *_ = struct.unpack("<9I", body)
            self.transmit(object_id, event_id, data)
        elif call == 16:
            self.set_data(body)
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
            list_type, request = struct.unpack("<2I", body)
            payload = airport_list() if list_type == 0 else b""
            self.send(18, struct.pack("<4I", request, int(bool(payload)), 0, 1) + payload)
        elif call == 0x45:
            definition, = struct.unpack_from("<I", body)
            self.facility_definitions[definition].append(decode_string(body[4:]).upper())
        elif call == 0x46:
            definition, request = struct.unpack_from("<2I", body)
            if decode_string(body[8:24]).upper() == "KPAE":
                for payload in facility_data(request, self.facility_definitions.get(definition, [])):
                    self.send(28, payload)
            self.send(29, struct.pack("<I", request))
        elif call not in (6, 7, 9):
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
