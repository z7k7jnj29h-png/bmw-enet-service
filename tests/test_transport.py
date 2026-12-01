import json

import pytest

from bmwsvc.cli import main
from bmwsvc.hsfz import CTRL_DIAG, Frame, HsfzConnection, discover, parse_ident
from bmwsvc.simulator import FAKE_VIN, Simulator
from bmwsvc.uds import NegativeResponse, UdsClient, WriteBlocked


@pytest.fixture
def sim():
    with Simulator() as s:
        yield s


@pytest.fixture
def uds(sim):
    with HsfzConnection("127.0.0.1", sim.diag_port) as conn:
        yield UdsClient(conn, timeout=1.0)


def test_frame_encoding():
    f = Frame.diag(0xF4, 0x40, bytes([0x22, 0xF1, 0x90]))
    assert f.encode() == bytes.fromhex("00000005 0001 F4 40 22F190".replace(" ", ""))
    assert f.control == CTRL_DIAG and f.source == 0xF4 and f.target == 0x40


def test_parse_ident():
    v = parse_ident("169.254.1.2", f"DIAGADR10BMWMAC001A37ABCDEFBMWVIN{FAKE_VIN}".encode())
    assert v.vin == FAKE_VIN and v.mac == "001A37ABCDEF" and v.diag_address == "10"


def test_discover(sim):
    cars = discover(bind_ip="127.0.0.1", port=sim.ident_port, timeout=1.0,
                    targets=["127.0.0.1"])
    assert [c.vin for c in cars] == [FAKE_VIN]


def test_read_vin(uds):
    assert uds.read_vin() == FAKE_VIN


def test_response_pending_is_waited_for(uds):
    assert uds.read_did(0x40, 0xF18C) == b"FEM-SIM-0001"


def test_negative_response(uds):
    with pytest.raises(NegativeResponse) as e:
        uds.read_did(0x40, 0x1234)
    assert e.value.nrc == 0x31


def test_functional_scan(uds):
    found = [r.address for r in uds.request_functional(b"\x3E\x00", window=0.5)]
    assert found == [0x10, 0x12, 0x40, 0x60]


@pytest.mark.parametrize("req", ["2E F1 90 00", "31 01 00 00", "27 01", "10 02",
                                 "11 01", "14 FF FF FF"])
def test_writes_are_blocked(uds, req):
    with pytest.raises(WriteBlocked):
        uds.request(0x40, bytes.fromhex(req))


def test_cli_read_and_capture(sim, tmp_path, capsys):
    cap = tmp_path / "cap.jsonl"
    rc = main(["read", "--host", "127.0.0.1", "--port", str(sim.diag_port),
               "--capture", str(cap), "40", "F190"])
    assert rc == 0
    assert FAKE_VIN.encode().hex(" ") in capsys.readouterr().out
    dirs = [json.loads(line)["dir"] for line in cap.read_text().splitlines()]
    assert dirs[0] == "tx" and "rx" in dirs


def test_cli_raw_refuses_write(sim, capsys):
    rc = main(["raw", "--host", "127.0.0.1", "--port", str(sim.diag_port),
               "40", "2E F1 90 00"])
    assert rc == 2
    assert "not allowed in read-only mode" in capsys.readouterr().err
