"""Per-connection SimConnect radio and airport definitions for the synthetic server."""

import math
import struct
from collections import defaultdict

from . import airport

FORMATS = {1: "i", 2: "q", 3: "f", 4: "d", 5: "8s", 6: "32s",
           7: "64s", 8: "128s", 9: "256s", 10: "260s"}


def decode_string(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", errors="replace")


class UnsupportedCommand(ValueError):
    """A client requested an operation beyond the modelled aircraft controls."""


def radio_event(name: str, data: int) -> dict:
    if name in ("COM_RADIO_SET_HZ", "COM2_RADIO_SET_HZ"):
        return {"com1" if name == "COM_RADIO_SET_HZ" else "com2": data / 1e6}
    if name == "XPNDR_SET":
        return {"squawk": f"{data:04x}"}
    if name in ("XPNDR_IDENT_ON", "XPNDR_IDENT_OFF"):
        return {"xpdr_ident": name.endswith("ON")}
    if name in ("COM1_TRANSMIT_SELECT", "COM2_TRANSMIT_SELECT"):
        return {"tx_radio": int(name[3])}
    raise UnsupportedCommand(f"Unsupported event {name}")


def radio_data(body: bytes, definitions: dict) -> dict:
    """Decode the entire SetDataOnSimObject transaction before changing any state."""
    definition, object_id, flags, count, size = struct.unpack_from("<5I", body)
    fields = definitions.get(definition, [])
    if object_id != 0 or flags or count != 1 or not fields:
        raise UnsupportedCommand("Unsupported set data options")
    fmt = "<" + "".join(FORMATS[datatype] for _, datatype in fields)
    if size != len(body) - 20 or size != struct.calcsize(fmt):
        raise ValueError("Set data size does not match definition")
    updates = {}
    for (name, _), value in zip(fields, struct.unpack_from(fmt, body, 20)):
        if name not in ("TRANSPONDER STATE:1", "TRANSPONDER CODE:1"):
            raise UnsupportedCommand(f"Unsupported field {name}")
        if name == "TRANSPONDER STATE:1" and value in range(6):
            updates["xpdr_mode"] = int(value)
        elif (name == "TRANSPONDER CODE:1" and isinstance(value, (int, float))
              and 0 <= value <= 0x7777 and value == int(value)):
            updates["squawk"] = f"{int(value):04x}"
        else:
            raise ValueError(f"Invalid value for {name}")
    return updates


class Facilities:
    def __init__(self):
        self.definitions = defaultdict(list)

    def replies(self, call: int, body: bytes, icao: str, pack=None, layouts=None):
        pack = pack or airport.PACKS[icao]
        # LocalTC refreshes its disk cache from received facilities. A taxi map
        # is a subset, so advertise the field and let LocalTC use its full file.
        if getattr(pack, "synthetic", False):
            pack = airport.KPAE
        if call == 0x49:
            list_type, request = struct.unpack("<2I", body)
            available = {icao:pack, **(layouts or {})}
            payload = b"".join(airport.airport_list(item) for item in available.values()) if list_type == 0 else b""
            yield 18, struct.pack("<4I",request,len(available) if payload else 0,0,1)+payload
        elif call == 0x45:
            definition, = struct.unpack_from("<I", body)
            self.definitions[definition].append(decode_string(body[4:]).upper())
        elif call == 0x46:
            definition, request = struct.unpack_from("<2I", body)
            requested = decode_string(body[8:24]).upper()
            pack = (layouts or {}).get(requested,pack if requested == icao else None)
            if getattr(pack,"synthetic",False):
                pack = airport.KPAE
            if isinstance(pack, airport.AirportPack) or getattr(pack,"open_data",False):
                for payload in airport.facility_data(request, self.definitions.get(definition, []), pack):
                    yield 28, payload
            yield 29, struct.pack("<I", request)


def distance_m(a, b) -> float:
    """Horizontal great-circle distance, including across the date line."""
    lat1, lat2 = math.radians(a.latitude), math.radians(b.latitude)
    delta = math.radians(b.longitude - a.longitude)
    hav = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(delta / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(min(1., hav)))
