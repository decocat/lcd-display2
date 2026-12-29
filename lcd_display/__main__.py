"""Command line: the daemon, and commands that talk to it."""

import argparse
import asyncio
import json
import logging
import socket
import sys

from . import config
from .daemon import serve, socket_path


def request(message: dict) -> dict:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3)
        try:
            s.connect(str(socket_path()))
        except OSError:
            sys.exit("lcd-display: the daemon is not running")
        s.sendall(json.dumps(message).encode() + b"\n")
        reply = json.loads(s.makefile().readline())
    if "error" in reply:
        sys.exit(f"lcd-display: {reply['error']}")
    return reply


def main() -> None:
    parser = argparse.ArgumentParser(prog="lcd-display")
    commands = parser.add_subparsers(dest="command", required=True)
    daemon = commands.add_parser("daemon", help="drive the LCD")
    daemon.add_argument("--config", help=f"TOML file (default: {config.default_path()})")
    daemon.add_argument("--port", help="serial device; overrides the config")
    commands.add_parser("next", help="switch to the next app")
    commands.add_parser("prev", help="switch to the previous app")
    app = commands.add_parser("app", help="switch to an app by name")
    app.add_argument("name")
    commands.add_parser("auto", help="end a manual switch and follow what is going on")
    key = commands.add_parser("key", help="press a menu key")
    key.add_argument("key", choices=("up", "down", "left", "right", "ins", "del"))
    notify = commands.add_parser("notify", help="show an overlay")
    notify.add_argument("line1")
    notify.add_argument("line2", nargs="?", default="")
    notify.add_argument("--icon", default="info")
    notify.add_argument("--seconds", type=float, default=5.0)
    commands.add_parser("status", help="show the apps and the connection")
    args = vars(parser.parse_args())

    if args["command"] == "daemon":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        try:
            settings = config.load(args["config"])
        except (OSError, ValueError) as e:
            sys.exit(f"lcd-display: config: {e}")
        if args["port"]:
            settings = {**settings, "port": args["port"]}
        try:
            asyncio.run(serve(settings))
        except ValueError as e:
            sys.exit(f"lcd-display: {e}")
        return

    reply = request(args)
    if args["command"] == "status":
        print("board:", "connected" if reply["connected"] else "not answering")
        if not reply["auto"]:
            print("switching: manual")
        elif reply["manual_for"]:
            print(f"switching: manual for {reply['manual_for'] / 60:.0f} more min")
        else:
            print("switching: auto")
        for name in reply["apps"]:
            print("*" if name == reply["app"] else " ", name)


if __name__ == "__main__":
    main()
