"""Command line entry point: `zigpi bridge` and `zigpi discover`."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from contextlib import suppress

from .bridge import run
from .config import ConfigError, load
from .discover import discover


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zigpi", description="Control Tapo bulbs from a Zigbee dimmer switch.")
    parser.add_argument("--config", help="config file (default: $ZIGPI_CONFIG, then ~/.config/zigpi/config.toml)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("bridge", help="run the bridge (what the systemd service runs)")
    discover_parser = commands.add_parser("discover", help="list Tapo devices, to find addresses for [[groups]]")
    discover_parser.add_argument("hosts", nargs="*", metavar="HOST", help="ask only these addresses")
    args = parser.parse_args(argv)

    try:
        config = load(args.config)
    except ConfigError as exc:
        print(f"zigpi: {exc}", file=sys.stderr)
        return 2

    if args.command == "discover":
        print("ADDRESS\tALIAS\tMODEL\tMAC")
        for row in asyncio.run(discover(config.tapo, args.hosts)):
            print(row)
        return 0

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with suppress(KeyboardInterrupt):
        asyncio.run(run(config))
    return 0


if __name__ == "__main__":
    sys.exit(main())
