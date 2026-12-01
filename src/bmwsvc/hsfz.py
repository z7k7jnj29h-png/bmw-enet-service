"""HSFZ (BMW "High Speed Fahrzeugzugang") transport over ENET.

Frame layout (all big-endian):

    +----------------+--------------+------------------------------+
    | length (4 B)   | control (2B) | payload (length bytes)       |
    +----------------+--------------+------------------------------+

For diagnostic frames (control 0x0001) the payload is:

    source address (1 B) | target address (1 B) | UDS bytes...

The tester (us) is conventionally 0xF4. The gateway echoes each request
with control 0x0002 (acknowledge) before the ECU's real answer arrives as
another 0x0001 frame with source/target swapped.

Values below are taken from public documentation and open-source
implementations (e.g. EdiabasLib's ENET interface). Anything marked
VERIFY should be confirmed against a capture from the real car.
"""

from __future__ import annotations

import json
import re
import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional

DIAG_PORT = 6801          # TCP: diagnostic channel
CONTROL_PORT = 6811       # UDP: vehicle identification broadcast
TESTER_ADDRESS = 0xF4
FUNCTIONAL_ADDRESS = 0xDF  # "all ECUs" broadcast address

HEADER = struct.Struct(">IH")
MAX_PAYLOAD = 0x10000     # sanity limit, real telegrams are far smaller

# Control words
CTRL_DIAG = 0x0001
CTRL_ACK = 0x0002
CTRL_IDENT = 0x0011
CTRL_ALIVE_CHECK = 0x0012
CTRL_ALIVE_RESPONSE = 0x0013   # VERIFY payload format on the car
CTRL_ERRORS = {
    0x0040: "incorrect tester address",
    0x0041: "incorrect control word",
    0x0042: "incorrect format",
    0x0043: "incorrect destination address",
    0x0044: "message too large",
    0x0045: "diagnostic application not ready",
    0x00FF: "out of memory",
}


class HsfzError(Exception):
    pass


@dataclass
class Frame:
    control: int
    payload: bytes

    def encode(self) -> bytes:
        return HEADER.pack(len(self.payload), self.control) + self.payload

    # Diagnostic helpers -------------------------------------------------
    @property
    def is_diag(self) -> bool:
        return self.control == CTRL_DIAG and len(self.payload) >= 2

    @property
    def source(self) -> int:
        return self.payload[0]

    @property
    def target(self) -> int:
        return self.payload[1]

    @property
    def data(self) -> bytes:
        return self.payload[2:]

    @classmethod
    def diag(cls, source: int, target: int, data: bytes) -> "Frame":
        return cls(CTRL_DIAG, bytes([source, target]) + bytes(data))


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise HsfzError("connection closed by vehicle")
        buf += chunk
    return bytes(buf)


def read_frame(sock: socket.socket) -> Frame:
    length, control = HEADER.unpack(recv_exact(sock, HEADER.size))
    if length > MAX_PAYLOAD:
        raise HsfzError(f"implausible frame length {length}")
    payload = recv_exact(sock, length) if length else b""
    return Frame(control, payload)


# ---------------------------------------------------------------------------
# Capture log: every frame in/out as JSON lines. This is the raw material for
# phase 2 (working out which DIDs hold service history).
# ---------------------------------------------------------------------------
class CaptureLog:
    def __init__(self, path: Optional[str]):
        self._fh = open(path, "a", encoding="utf-8") if path else None

    def write(self, direction: str, frame: Frame) -> None:
        if not self._fh:
            return
        rec = {"t": round(time.time(), 4), "dir": direction,
               "ctrl": f"{frame.control:04X}", "payload": frame.payload.hex(" ")}
        self._fh.write(json.dumps(rec) + "\n")
        self._fh.flush()

    def close(self) -> None:
        if self._fh:
            self._fh.close()


class HsfzConnection:
    """A TCP diagnostic connection to the vehicle gateway."""

    def __init__(self, host: str, port: int = DIAG_PORT,
                 tester: int = TESTER_ADDRESS, connect_timeout: float = 5.0,
                 capture: Optional[str] = None):
        self.host = host
        self.port = port
        self.tester = tester
        self.capture = CaptureLog(capture)
        self.sock = socket.create_connection((host, port), timeout=connect_timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def close(self) -> None:
        try:
            self.sock.close()
        finally:
            self.capture.close()

    def __enter__(self) -> "HsfzConnection":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def send(self, frame: Frame) -> None:
        self.capture.write("tx", frame)
        self.sock.sendall(frame.encode())

    def send_diag(self, target: int, data: bytes) -> None:
        self.send(Frame.diag(self.tester, target, data))

    def receive(self, timeout: float) -> Optional[Frame]:
        """Return the next frame of interest, or None on timeout.

        Acks are dropped, alive checks are answered, error control words
        raise HsfzError.
        """
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            self.sock.settimeout(remaining)
            try:
                frame = read_frame(self.sock)
            except socket.timeout:
                return None
            self.capture.write("rx", frame)
            if frame.control == CTRL_ACK:
                continue
            if frame.control == CTRL_ALIVE_CHECK:
                self.send(Frame(CTRL_ALIVE_RESPONSE, bytes([0x00, self.tester])))
                continue
            if frame.control in CTRL_ERRORS:
                raise HsfzError(f"gateway error 0x{frame.control:04X}: "
                                f"{CTRL_ERRORS[frame.control]}")
            if frame.is_diag and frame.target == self.tester:
                return frame
            # Anything else (unknown control words, frames for other
            # testers) is logged and ignored.


# ---------------------------------------------------------------------------
# Vehicle discovery (UDP broadcast)
# ---------------------------------------------------------------------------
@dataclass
class Vehicle:
    ip: str
    vin: Optional[str] = None
    mac: Optional[str] = None
    diag_address: Optional[str] = None
    raw: str = field(default="", repr=False)


_IDENT_FIELDS = {
    "diag_address": re.compile(r"DIAGADR(\w{1,3}?)(?=BMW|$)"),
    "mac": re.compile(r"BMWMAC([0-9A-Fa-f]{12})"),
    "vin": re.compile(r"BMWVIN([A-HJ-NPR-Z0-9]{17})"),
}


def parse_ident(ip: str, payload: bytes) -> Vehicle:
    text = payload.decode("ascii", errors="replace")
    v = Vehicle(ip=ip, raw=text)
    for name, rx in _IDENT_FIELDS.items():
        m = rx.search(text)
        if m:
            setattr(v, name, m.group(1))
    return v


def discover(bind_ip: str = "", timeout: float = 3.0,
             port: int = CONTROL_PORT,
             targets: Iterable[str] = ("255.255.255.255",)) -> list[Vehicle]:
    """Broadcast an HSFZ identification request and collect answers.

    On Windows with several network adapters, pass the ENET adapter's own
    169.254.x.x address as bind_ip so the broadcast leaves on that cable.
    """
    found: dict[str, Vehicle] = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind((bind_ip, 0))
        request = Frame(CTRL_IDENT, b"").encode()
        for t in targets:
            s.sendto(request, (t, port))
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            s.settimeout(remaining)
            try:
                data, (ip, _) = s.recvfrom(4096)
            except socket.timeout:
                break
            if len(data) < HEADER.size:
                continue
            length, control = HEADER.unpack_from(data)
            if control != CTRL_IDENT or length == 0:
                continue  # our own broadcast echoed back, or noise
            found[ip] = parse_ident(ip, data[HEADER.size:HEADER.size + length])
    finally:
        s.close()
    return list(found.values())


