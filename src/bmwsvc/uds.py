"""Minimal UDS (ISO 14229) client on top of an HSFZ connection.

Phase 1 is deliberately READ-ONLY: `UdsClient.request` refuses any service
that is not on READ_ONLY_SERVICES. Writing comes in phase 4, behind
backups, dry-run and read-back verification.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from .hsfz import FUNCTIONAL_ADDRESS, HsfzConnection

SID_DIAG_SESSION = 0x10
SID_READ_DTC = 0x19
SID_READ_DID = 0x22
SID_TESTER_PRESENT = 0x3E
NEGATIVE_RESPONSE = 0x7F
NRC_RESPONSE_PENDING = 0x78

# Services that cannot change anything stored in a module.
READ_ONLY_SERVICES = {SID_READ_DTC, SID_READ_DID, SID_TESTER_PRESENT}

NRC_NAMES = {
    0x10: "generalReject",
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x14: "responseTooLong",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x31: "requestOutOfRange",
    0x33: "securityAccessDenied",
    0x35: "invalidKey",
    0x36: "exceedNumberOfAttempts",
    0x37: "requiredTimeDelayNotExpired",
    0x72: "generalProgrammingFailure",
    0x78: "requestCorrectlyReceived-ResponsePending",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}

# Well-known ISO 14229 identification DIDs. BMW-specific service-history
# DIDs are deliberately NOT listed: they get filled in from phase 2
# captures, not guessed.
STANDARD_DIDS = {
    0xF186: "activeDiagnosticSession",
    0xF187: "sparePartNumber",
    0xF18A: "systemSupplierId",
    0xF18B: "ecuManufacturingDate",
    0xF18C: "ecuSerialNumber",
    0xF190: "VIN",
    0xF191: "ecuHardwareNumber",
    0xF195: "systemSupplierSoftwareVersion",
}


class UdsError(Exception):
    pass


class NegativeResponse(UdsError):
    def __init__(self, address: int, sid: int, nrc: int):
        self.address, self.sid, self.nrc = address, sid, nrc
        super().__init__(f"ECU 0x{address:02X} rejected service 0x{sid:02X}: "
                         f"NRC 0x{nrc:02X} {NRC_NAMES.get(nrc, 'unknown')}")


class WriteBlocked(UdsError):
    pass


@dataclass
class Response:
    address: int
    data: bytes


class UdsClient:
    def __init__(self, conn: HsfzConnection, timeout: float = 2.0,
                 pending_timeout: float = 10.0):
        self.conn = conn
        self.timeout = timeout
        self.pending_timeout = pending_timeout

    @staticmethod
    def check_read_only(data: bytes) -> None:
        if not data:
            raise UdsError("empty request")
        sid = data[0]
        if sid in READ_ONLY_SERVICES:
            return
        if sid == SID_DIAG_SESSION and len(data) == 2 and data[1] == 0x01:
            return  # returning to the default session is harmless
        raise WriteBlocked(f"service 0x{sid:02X} is not allowed in read-only mode")

    def request(self, address: int, data: bytes) -> bytes:
        """Send one physical request and return the positive response bytes."""
        data = bytes(data)
        self.check_read_only(data)
        sid = data[0]
        self.conn.send_diag(address, data)
        timeout = self.timeout
        while True:
            frame = self.conn.receive(timeout)
            if frame is None:
                raise UdsError(f"no response from ECU 0x{address:02X}")
            if frame.source != address:
                continue
            resp = frame.data
            if len(resp) >= 3 and resp[0] == NEGATIVE_RESPONSE and resp[1] == sid:
                if resp[2] == NRC_RESPONSE_PENDING:
                    timeout = self.pending_timeout
                    continue
                raise NegativeResponse(address, sid, resp[2])
            if resp and resp[0] == sid + 0x40:
                return resp
            # Unrelated answer (e.g. late reply to an earlier request): skip.

    def request_functional(self, data: bytes, window: float = 1.5) -> list[Response]:
        """Broadcast to all ECUs and collect every answer within `window`."""
        data = bytes(data)
        self.check_read_only(data)
        sid = data[0]
        self.conn.send_diag(FUNCTIONAL_ADDRESS, data)
        out: dict[int, Response] = {}
        deadline = time.monotonic() + window
        while (remaining := deadline - time.monotonic()) > 0:
            frame = self.conn.receive(remaining)
            if frame is None:
                break
            resp = frame.data
            if resp and (resp[0] == sid + 0x40 or
                         (resp[0] == NEGATIVE_RESPONSE and len(resp) > 1 and resp[1] == sid)):
                out.setdefault(frame.source, Response(frame.source, resp))
        return sorted(out.values(), key=lambda r: r.address)

    # Convenience ----------------------------------------------------------
    def read_did(self, address: int, did: int) -> bytes:
        resp = self.request(address, bytes([SID_READ_DID, did >> 8, did & 0xFF]))
        if len(resp) < 3 or (resp[1] << 8 | resp[2]) != did:
            raise UdsError(f"unexpected ReadDID answer: {resp.hex(' ')}")
        return resp[3:]

    def tester_present(self, address: int) -> bool:
        try:
            self.request(address, bytes([SID_TESTER_PRESENT, 0x00]))
            return True
        except UdsError:
            return False

    def read_vin(self, addresses=(0x10, 0x40)) -> Optional[str]:
        for addr in addresses:
            try:
                raw = self.read_did(addr, 0xF190)
            except UdsError:
                continue
            vin = raw.decode("ascii", errors="replace").strip("\x00 ")
            if vin:
                return vin
        return None
