"""Entry point for the Windows .exe: opens the GUI window directly."""

import argparse
import logging
import sys

from . import __version__


def main() -> int:
    p = argparse.ArgumentParser(prog="bmwsvc-gui")
    p.add_argument("--demo", action="store_true", help="start in demo mode")
    p.add_argument("--host", help="vehicle IP (default: discover)")
    p.add_argument("--bind", default="", help="ENET adapter IP for discovery")
    p.add_argument("--browser", action="store_true", help="use a browser tab instead of a window")
    args = p.parse_args()
    from .gui.server import data_dir, run
    log = data_dir() / "bmwsvc.log"
    # The exe has no console, so anything that goes wrong must land in a file.
    logging.basicConfig(filename=log, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.info("start %s args=%s", __version__, vars(args))
    try:
        run(mode="demo" if args.demo else "car", host=args.host, bind=args.bind,
            browser=args.browser)
    except Exception:
        logging.exception("crashed")
        if args.browser:
            raise
        logging.info("desktop window failed, falling back to browser")
        run(mode="demo" if args.demo else "car", host=args.host, bind=args.bind,
            browser=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
