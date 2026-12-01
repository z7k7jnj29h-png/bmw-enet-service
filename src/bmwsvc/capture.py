"""Read Wireshark captures (pcap / pcapng) and decode the HSFZ traffic in them.

Used for phase 2: working out which modules and DIDs ISTA, Tool32 or other
tools use. Pure standard library; no Wireshark needed to run it.

    bmwsvc decode research/captures/01connect.pcapng
    bmwsvc decode capture.pcapng --ecu 63 --full
"""

from __future__ import annotations

import collections
import struct
from dataclasses import dataclass
from typing import Iterator

from .hsfz import CONTROL_PORT, DIAG_PORT, parse_ident

LINKTYPE_ETHERNET = 1


@dataclass
class HsfzFrame:
    t: float
    direction: str      # "tx" = tester -> car, "rx" = car -> tester
    control: int
    payload: bytes

    @property
    def is_diag(self) -> bool:
        return self.control == 0x0001 and len(self.payload) >= 3

    @property
    def ecu(self) -> int:
        """The module this frame concerns (target for tx, source for rx)."""
        return self.payload[1] if self.direction == "tx" else self.payload[0]

    @property
    def uds(self) -> bytes:
        return self.payload[2:]


# ---------------------------------------------------------------------------
# pcap / pcapng
# ---------------------------------------------------------------------------
def read_packets(data: bytes) -> Iterator[tuple[float, int, bytes]]:
    """Yield (timestamp_seconds, linktype, packet_bytes)."""
    if data[:4] == b"\x0a\x0d\x0d\x0a":
        yield from _pcapng(data)
    elif data[:4] in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4",
                      b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d"):
        yield from _pcap(data)
    else:
        raise ValueError("not a pcap or pcapng file")


def _pcap(data: bytes):
    e = "<" if data[:4] in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1") else ">"
    frac = 1e-9 if data[:4] in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d") else 1e-6
    linktype = struct.unpack_from(e + "I", data, 20)[0]
    off = 24
    while off + 16 <= len(data):
        sec, sub, cap, _ = struct.unpack_from(e + "IIII", data, off)
        yield sec + sub * frac, linktype, data[off + 16:off + 16 + cap]
        off += 16 + cap


def _pcapng(data: bytes):
    off, e = 0, "<"
    ifaces: list[list] = []          # [linktype, tick_seconds]
    while off + 12 <= len(data):
        if data[off:off + 4] == b"\x0a\x0d\x0d\x0a":            # section header
            e = "<" if data[off + 8:off + 12] == b"\x4d\x3c\x2b\x1a" else ">"
            ifaces = []
        btype, blen = struct.unpack_from(e + "II", data, off)
        if blen < 12 or off + blen > len(data):
            break
        body = data[off + 8:off + blen - 4]
        if btype == 1:                                          # interface
            linktype = struct.unpack_from(e + "H", body, 0)[0]
            tick = 1e-6
            o = 8
            while o + 4 <= len(body):                           # options
                code, ln = struct.unpack_from(e + "HH", body, o)
                if code == 0:
                    break
                if code == 9 and ln >= 1:                       # if_tsresol
                    v = body[o + 4]
                    tick = 2.0 ** -(v & 0x7F) if v & 0x80 else 10.0 ** -v
                o += 4 + ((ln + 3) & ~3)
            ifaces.append([linktype, tick])
        elif btype == 6:                                        # enhanced packet
            iface, hi, lo, cap, _ = struct.unpack_from(e + "IIIII", body, 0)
            lt, tick = ifaces[iface] if iface < len(ifaces) else (LINKTYPE_ETHERNET, 1e-6)
            yield ((hi << 32) | lo) * tick, lt, body[20:20 + cap]
        elif btype == 3:                                        # simple packet
            orig = struct.unpack_from(e + "I", body, 0)[0]
            lt = ifaces[0][0] if ifaces else LINKTYPE_ETHERNET
            yield 0.0, lt, body[4:4 + orig]
        off += blen


def _ip_layers(pkt: bytes):
    """Ethernet/IPv4 -> (proto, src, dst, sport, dport, seq, payload) or None."""
    if len(pkt) < 34:
        return None
    eth, off = struct.unpack_from("!H", pkt, 12)[0], 14
    if eth == 0x8100:
        eth, off = struct.unpack_from("!H", pkt, 16)[0], 18
    if eth != 0x0800:
        return None
    ihl = (pkt[off] & 0x0F) * 4
    total = struct.unpack_from("!H", pkt, off + 2)[0]
    proto = pkt[off + 9]
    src, dst = pkt[off + 12:off + 16], pkt[off + 16:off + 20]
    l4, end = off + ihl, min(off + total, len(pkt))
    if proto == 6 and l4 + 20 <= end:
        sp, dp, seq = struct.unpack_from("!HHI", pkt, l4)
        doff = (pkt[l4 + 12] >> 4) * 4
        return "tcp", src, dst, sp, dp, seq, pkt[l4 + doff:end]
    if proto == 17 and l4 + 8 <= end:
        sp, dp = struct.unpack_from("!HH", pkt, l4)
        return "udp", src, dst, sp, dp, 0, pkt[l4 + 8:end]
    return None


def _ip(b: bytes) -> str:
    return ".".join(map(str, b))


# ---------------------------------------------------------------------------
# HSFZ extraction
# ---------------------------------------------------------------------------
def hsfz_frames(data: bytes, port: int = DIAG_PORT) -> Iterator[HsfzFrame]:
    """Reassemble HSFZ frames from the TCP streams on `port`, per direction."""
    bufs: dict[tuple, bytearray] = collections.defaultdict(bytearray)
    seen: set[tuple] = set()
    for t, lt, pkt in read_packets(data):
        if lt != LINKTYPE_ETHERNET:
            continue
        layers = _ip_layers(pkt)
        if not layers or layers[0] != "tcp" or port not in (layers[3], layers[4]):
            continue
        _, src, dst, sp, dp, seq, payload = layers
        key = (src, sp, dst, dp)
        if not payload or (key, seq) in seen:       # skip retransmissions
            continue
        seen.add((key, seq))
        buf = bufs[key]
        buf += payload
        while len(buf) >= 6:
            length, control = struct.unpack_from("!IH", buf)
            if length > 0x100000:                   # lost sync: drop buffer
                buf.clear()
                break
            if len(buf) < 6 + length:
                break
            yield HsfzFrame(t, "tx" if dp == port else "rx", control,
                            bytes(buf[6:6 + length]))
            del buf[:6 + length]


def idents(data: bytes) -> list:
    """Vehicle identification answers (UDP 6811) found in the capture."""
    out, seen = [], set()
    for _, lt, pkt in read_packets(data):
        layers = _ip_layers(pkt) if lt == LINKTYPE_ETHERNET else None
        if not layers or layers[0] != "udp" or layers[3] != CONTROL_PORT:
            continue
        payload = layers[6]
        if len(payload) > 6 and payload not in seen:
            seen.add(payload)
            out.append(parse_ident(_ip(layers[1]), payload[6:]))
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
SERVICE_NAMES = {
    0x10: "DiagnosticSessionControl", 0x11: "ECUReset", 0x14: "ClearDTC",
    0x19: "ReadDTC", 0x22: "ReadDID", 0x27: "SecurityAccess", 0x29: "Authentication",
    0x2C: "DynamicallyDefineDID", 0x2E: "WriteDID", 0x2F: "IOControl",
    0x31: "RoutineControl", 0x34: "RequestDownload", 0x3E: "TesterPresent",
    0x85: "ControlDTCSetting",
}
WRITE_SERVICES = {0x11, 0x14, 0x2C, 0x2E, 0x2F, 0x31, 0x34, 0x85}


def _ascii(b: bytes) -> str:
    return "".join(chr(x) if 32 <= x < 127 else "." for x in b)


def report(data: bytes, ecu: int | None = None, full: bool = False) -> str:
    lines: list[str] = []
    for v in idents(data):
        lines.append(f"Vehicle {v.ip}: VIN {v.vin}  MAC {v.mac}  DIAGADR {v.diag_address}")
    frames = [f for f in hsfz_frames(data) if f.is_diag]
    if not frames:
        lines.append("No HSFZ diagnostic traffic on TCP 6801.")
        return "\n".join(lines)

    answering = sorted({f.ecu for f in frames if f.direction == "rx"})
    lines.append(f"{len(frames)} diagnostic frames; modules answering: "
                 + " ".join(f"{a:02X}" for a in answering))

    services = collections.Counter((f.ecu, f.uds[0]) for f in frames if f.direction == "tx")
    writes = [(e, s, n) for (e, s), n in services.items() if s in WRITE_SERVICES]
    if writes:
        lines.append("Requests that change state (writes/routines):")
        for e, s, n in sorted(writes):
            lines.append(f"  {e:02X}  {SERVICE_NAMES.get(s, hex(s))} x{n}")

    dids = collections.defaultdict(set)
    for f in frames:
        if f.direction == "tx" and len(f.uds) >= 3 and f.uds[0] == 0x22:
            dids[f.ecu].add(f.uds[1] << 8 | f.uds[2])
    lines.append("DIDs read per module:")
    for e in sorted(dids):
        lines.append(f"  {e:02X}: " + " ".join(f"{d:04X}" for d in sorted(dids[e])))

    if ecu is not None or full:
        lines.append("Exchange log:")
        for f in frames:
            if ecu is not None and f.ecu != ecu:
                continue
            arrow = ">>" if f.direction == "tx" else "<<"
            body = f.uds.hex(" ")
            if not full and len(body) > 120:
                body = body[:120] + " ..."
            lines.append(f"  {f.ecu:02X} {arrow} {body}   |{_ascii(f.uds[1:])[:48]}|")
    return "\n".join(lines)
