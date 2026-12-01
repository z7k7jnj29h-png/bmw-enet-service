"""Entry point for the Windows .exe: opens the GUI window directly."""

import argparse
import sys


def main() -> int:
    p = argparse.ArgumentParser(prog="bmwsvc-gui")
    p.add_argument("--demo", action="store_true", help="start in demo mode")
    p.add_argument("--host", help="vehicle IP (default: discover)")
    p.add_argument("--bind", default="", help="ENET adapter IP for discovery")
    p.add_argument("--browser", action="store_true", help="use a browser tab instead of a window")
    args = p.parse_args()
    from .gui.server import run
    run(mode="demo" if args.demo else "car", host=args.host, bind=args.bind,
        browser=args.browser)
    return 0


if __name__ == "__main__":
    sys.exit(main())
