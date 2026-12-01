import struct

from bmwsvc.capture import hsfz_frames, idents, report
from bmwsvc.hsfz import Frame


def _ip(s):
    return bytes(int(x) for x in s.split("."))


def _tcp(src, dst, sp, dp, seq, payload):
    tcp = struct.pack("!HHIIBBHHH", sp, dp, seq, 0, 5 << 4, 0x18, 65535, 0, 0) + payload
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), 0, 0, 64, 6, 0, _ip(src), _ip(dst)) + tcp
    return b"\x00" * 12 + b"\x08\x00" + ip


def _udp(src, dst, sp, dp, payload):
    udp = struct.pack("!HHHH", sp, dp, 8 + len(payload), 0) + payload
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0, _ip(src), _ip(dst)) + udp
    return b"\x00" * 12 + b"\x08\x00" + ip


def _pcapng(packets):
    shb_body = struct.pack("<IHHq", 0x1A2B3C4D, 1, 0, -1)
    out = struct.pack("<II", 0x0A0D0D0A, 12 + len(shb_body)) + shb_body + struct.pack("<I", 12 + len(shb_body))
    idb_body = struct.pack("<HHI", 1, 0, 0)
    out += struct.pack("<II", 1, 12 + len(idb_body)) + idb_body + struct.pack("<I", 12 + len(idb_body))
    for i, pkt in enumerate(packets):
        pad = pkt + b"\x00" * (-len(pkt) % 4)
        body = struct.pack("<IIIII", 0, 0, i * 1000, len(pkt), len(pkt)) + pad
        out += struct.pack("<II", 6, 12 + len(body)) + body + struct.pack("<I", 12 + len(body))
    return out


CAR, PC = "169.254.97.21", "169.254.73.83"
VIN = "WBA1R51050SM00001"


def sample():
    req = Frame.diag(0xF4, 0x10, bytes.fromhex("22 F1 90")).encode()
    ack = Frame(0x0002, bytes.fromhex("F4 10 22 F1 90")).encode()
    resp = Frame.diag(0x10, 0xF4, bytes.fromhex("62 F1 90") + VIN.encode()).encode()
    write = Frame.diag(0xF4, 0x60, bytes.fromhex("2E D1 20 14 00")).encode()
    ident = Frame(0x0011, f"DIAGADR10BMWMAC001A37000001BMWVIN{VIN}".encode()).encode()
    return _pcapng([
        _udp(CAR, PC, 6811, 50000, ident),
        _tcp(PC, CAR, 50001, 6801, 1, req),
        _tcp(CAR, PC, 6801, 50001, 1, ack + resp[:10]),     # response split across segments
        _tcp(CAR, PC, 6801, 50001, 2, resp[10:]),
        _tcp(CAR, PC, 6801, 50001, 2, resp[10:]),           # retransmission, ignored
        _tcp(PC, CAR, 50001, 6801, 2, write),
    ])


def test_reassembles_and_skips_retransmissions():
    frames = list(hsfz_frames(sample()))
    assert [(f.direction, f.control) for f in frames] == [
        ("tx", 1), ("rx", 2), ("rx", 1), ("tx", 1)]
    assert frames[2].uds[3:].decode() == VIN and frames[2].ecu == 0x10


def test_idents():
    [v] = idents(sample())
    assert v.vin == VIN and v.ip == CAR


def test_report_flags_writes_and_lists_dids():
    text = report(sample(), ecu=0x10)
    assert "modules answering: 10" in text
    assert "60  WriteDID x1" in text
    assert "10: F190" in text
    assert "10 << 62 f1 90" in text
