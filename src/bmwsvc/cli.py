"""Command line entry point: `bmwsvc <command>`.

Every command in phase 1 is read-only.
"""

from __future__ import annotations

import argparse
import sys
import time

from . import __version__
from .ecus import label
from .hsfz import CONTROL_PORT, DIAG_PORT, HsfzConnection, HsfzError, discover
from .uds import STANDARD_DIDS, UdsClient, UdsError


def _int(text: str) -> int:
    return int(text, 0) if text.lower().startswith("0x") else int(text, 16)


def _resolve_host(args) -> str:
    if args.host:
        return args.host
    cars = discover(bind_ip=args.bind, port=args.ident_port)
    if not cars:
        sys.exit("No vehicle answered. Check the ENET cable, ignition on, and "
                 "that the laptop has a 169.254.x.x address (or pass --host).")
    if len(cars) > 1:
        sys.exit("Several vehicles answered; pick one with --host: " +
                 ", ".join(c.ip for c in cars))
    print(f"Using vehicle at {cars[0].ip} (VIN {cars[0].vin or '?'})")
    return cars[0].ip


def _connect(args) -> HsfzConnection:
    return HsfzConnection(_resolve_host(args), port=args.port, capture=args.capture)


def cmd_discover(args) -> int:
    cars = discover(bind_ip=args.bind, timeout=args.timeout, port=args.ident_port,
                    targets=[args.target])
    if not cars:
        print("No vehicle found.")
        return 1
    for c in cars:
        print(f"{c.ip:15}  VIN {c.vin or '?':17}  MAC {c.mac or '?'}  "
              f"DIAGADR {c.diag_address or '?'}")
        if args.verbose:
            print(f"   raw: {c.raw}")
    return 0


def cmd_scan(args) -> int:
    with _connect(args) as conn:
        uds = UdsClient(conn, timeout=args.timeout)
        if args.probe:
            found = [a for a in range(0x01, 0xF0) if uds.tester_present(a)]
        else:
            found = [r.address for r in uds.request_functional(bytes([0x3E, 0x00]))]
        if not found:
            print("No ECU answered.")
            return 1
        for a in found:
            print(f"0x{a:02X}  {label(a)}")
    return 0


def cmd_info(args) -> int:
    with _connect(args) as conn:
        uds = UdsClient(conn, timeout=args.timeout)
        print(f"VIN: {uds.read_vin() or '(not readable)'}")
        for did, name in STANDARD_DIDS.items():
            try:
                raw = uds.read_did(args.ecu, did)
            except UdsError:
                continue
            text = raw.decode("ascii", errors="replace") if raw.isascii() else ""
            print(f"  0x{did:04X} {name:32} {raw.hex(' ')}  {text}")
    return 0


def cmd_read(args) -> int:
    rc = 0
    with _connect(args) as conn:
        uds = UdsClient(conn, timeout=args.timeout)
        for did in args.did:
            try:
                raw = uds.read_did(args.ecu, did)
                print(f"0x{args.ecu:02X} 0x{did:04X}: {raw.hex(' ')}")
            except UdsError as e:
                print(f"0x{args.ecu:02X} 0x{did:04X}: {e}")
                rc = 1
    return rc


def cmd_raw(args) -> int:
    data = bytes.fromhex(args.hex)
    with _connect(args) as conn:
        uds = UdsClient(conn, timeout=args.timeout)
        resp = uds.request(args.ecu, data)   # refuses non read-only services
        print(resp.hex(" "))
    return 0


def cmd_sim(args) -> int:
    from .simulator import Simulator
    with Simulator(host=args.listen, diag_port=args.port,
                   ident_port=args.ident_port) as sim:
        print(f"Simulator: HSFZ TCP {args.listen}:{sim.diag_port}, "
              f"ident UDP {args.listen}:{sim.ident_port}. Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    return 0


def cmd_decode(args) -> int:
    from .capture import report
    with open(args.file, "rb") as fh:
        print(report(fh.read(), ecu=args.ecu, full=args.full))
    return 0


def cmd_gui(args) -> int:
    from .gui.server import run
    run(mode="demo" if args.demo else "car", host=args.host, bind=args.bind,
        browser=args.browser)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bmwsvc", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    def conn_opts(sp, needs_host=True):
        sp.add_argument("--bind", default="",
                        help="local IP of the ENET adapter (for discovery)")
        sp.add_argument("--ident-port", type=int, default=CONTROL_PORT)
        sp.add_argument("--timeout", type=float, default=2.0)
        if needs_host:
            sp.add_argument("--host", help="vehicle IP (default: discover)")
            sp.add_argument("--port", type=int, default=DIAG_PORT)
            sp.add_argument("--capture", metavar="FILE",
                            help="append every frame to a JSONL capture file")

    sp = sub.add_parser("discover", help="find vehicles on the ENET cable")
    conn_opts(sp, needs_host=False)
    sp.add_argument("--target", default="255.255.255.255",
                    help="where to send the ident request (default: broadcast)")
    sp.add_argument("-v", "--verbose", action="store_true")
    sp.set_defaults(func=cmd_discover)

    sp = sub.add_parser("scan", help="list ECUs that answer")
    conn_opts(sp)
    sp.add_argument("--probe", action="store_true",
                    help="probe every address one by one (slow, thorough)")
    sp.set_defaults(func=cmd_scan)

    sp = sub.add_parser("info", help="VIN and standard ID data of one ECU")
    conn_opts(sp)
    sp.add_argument("--ecu", type=_int, default=0x40, help="ECU address (hex)")
    sp.set_defaults(func=cmd_info)

    sp = sub.add_parser("read", help="ReadDataByIdentifier")
    conn_opts(sp)
    sp.add_argument("ecu", type=_int, help="ECU address (hex), e.g. 40")
    sp.add_argument("did", type=_int, nargs="+", help="DID(s) (hex), e.g. F190")
    sp.set_defaults(func=cmd_read)

    sp = sub.add_parser("raw", help="send one read-only UDS request")
    conn_opts(sp)
    sp.add_argument("ecu", type=_int)
    sp.add_argument("hex", help='request bytes, e.g. "22 F1 90"')
    sp.set_defaults(func=cmd_raw)

    sp = sub.add_parser("decode", help="decode HSFZ traffic in a Wireshark capture")
    sp.add_argument("file", help=".pcapng or .pcap file")
    sp.add_argument("--ecu", type=_int, help="show the exchange log for one module (hex)")
    sp.add_argument("--full", action="store_true", help="full exchange log, no truncation")
    sp.set_defaults(func=cmd_decode)

    sp = sub.add_parser("gui", help="open the service manager window")
    sp.add_argument("--demo", action="store_true", help="start in demo mode")
    sp.add_argument("--host")
    sp.add_argument("--bind", default="")
    sp.add_argument("--browser", action="store_true")
    sp.set_defaults(func=cmd_gui)

    sp = sub.add_parser("sim", help="run the offline vehicle simulator")
    sp.add_argument("--listen", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=DIAG_PORT)
    sp.add_argument("--ident-port", type=int, default=CONTROL_PORT)
    sp.set_defaults(func=cmd_sim)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (HsfzError, UdsError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
