"""A fake F-series gateway for offline testing.

It speaks HSFZ on TCP (diagnostics) and UDP (identification), answers
TesterPresent and ReadDataByIdentifier for a handful of made-up ECUs, sends
the gateway-style acknowledge before each answer, and can emit
"response pending" (NRC 0x78) to exercise that path.

All data here is invented. It is a test fixture, not a model of a real car.
"""

from __future__ import annotations

import socket
import socketserver
import threading
from dataclasses import dataclass, field

from .hsfz import (CTRL_ACK, CTRL_DIAG, CTRL_IDENT, FUNCTIONAL_ADDRESS, Frame,
                   HsfzError, read_frame)

FAKE_VIN = "WBA1R51050SM00001"


@dataclass
class FakeEcu:
    dids: dict[int, bytes] = field(default_factory=dict)
    slow_dids: set[int] = field(default_factory=set)   # answer with 0x78 first


def default_ecus() -> dict[int, FakeEcu]:
    return {
        0x10: FakeEcu({0xF190: FAKE_VIN.encode()}),
        0x12: FakeEcu({0xF18C: b"DDE-SIM-0001"}),
        0x40: FakeEcu({0xF190: FAKE_VIN.encode(), 0xF18C: b"FEM-SIM-0001"},
                      slow_dids={0xF18C}),
        0x60: FakeEcu({0xF18C: b"KOMBI-SIM-01"}),
    }


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        sim: "Simulator" = self.server.sim  # type: ignore[attr-defined]
        sock: socket.socket = self.request
        while True:
            try:
                frame = read_frame(sock)
            except (HsfzError, OSError):
                return
            if not frame.is_diag:
                continue
            tester, target, req = frame.source, frame.target, frame.data
            # Gateway acknowledge: echo of the request with control 0x0002.
            sock.sendall(Frame(CTRL_ACK, frame.payload).encode())
            targets = list(sim.ecus) if target == FUNCTIONAL_ADDRESS else [target]
            for addr in targets:
                ecu = sim.ecus.get(addr)
                if ecu is None:
                    continue  # silence, like a missing module
                for resp in sim.answer(ecu, req, functional=target == FUNCTIONAL_ADDRESS):
                    sock.sendall(Frame.diag(addr, tester, resp).encode())


class _TcpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class Simulator:
    def __init__(self, host: str = "127.0.0.1", diag_port: int = 0,
                 ident_port: int = 0, ecus: dict[int, FakeEcu] | None = None):
        self.ecus = ecus if ecus is not None else default_ecus()
        self.tcp = _TcpServer((host, diag_port), _Handler)
        self.tcp.sim = self  # type: ignore[attr-defined]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind((host, ident_port))
        self.udp.settimeout(0.2)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    @property
    def diag_port(self) -> int:
        return self.tcp.server_address[1]

    @property
    def ident_port(self) -> int:
        return self.udp.getsockname()[1]

    # UDS behaviour ------------------------------------------------------
    @staticmethod
    def answer(ecu: FakeEcu, req: bytes, functional: bool = False) -> list[bytes]:
        if not req:
            return []
        sid = req[0]
        if sid == 0x3E:
            return [bytes([0x7E, 0x00])]
        if sid == 0x22 and len(req) == 3:
            did = req[1] << 8 | req[2]
            if did not in ecu.dids:
                return [] if functional else [bytes([0x7F, 0x22, 0x31])]
            ok = bytes([0x62, req[1], req[2]]) + ecu.dids[did]
            return [bytes([0x7F, 0x22, 0x78]), ok] if did in ecu.slow_dids else [ok]
        return [] if functional else [bytes([0x7F, sid, 0x11])]

    # Lifecycle ----------------------------------------------------------
    def _udp_loop(self) -> None:
        reply = Frame(CTRL_IDENT,
                      f"DIAGADR10BMWMAC001A37000001BMWVIN{FAKE_VIN}".encode()).encode()
        while not self._stop.is_set():
            try:
                data, addr = self.udp.recvfrom(64)
            except socket.timeout:
                continue
            except OSError:
                return
            if data == Frame(CTRL_IDENT, b"").encode():
                self.udp.sendto(reply, addr)

    def start(self) -> "Simulator":
        for target in (self.tcp.serve_forever, self._udp_loop):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)
        return self

    def stop(self) -> None:
        self._stop.set()
        self.tcp.shutdown()
        self.tcp.server_close()
        self.udp.close()

    def __enter__(self) -> "Simulator":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
