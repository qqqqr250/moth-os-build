"""Entry point: ``python3 -m deshell``."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from .app import Shell
from .config import DEFAULT_PATH, load_config

log = logging.getLogger(__name__)


def request_lock() -> int:
    """Ask the running shell to lock the session through ScreenSaver.Lock."""
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        connection.call_sync(
            "org.freedesktop.ScreenSaver",
            "/org/freedesktop/ScreenSaver",
            "org.freedesktop.ScreenSaver",
            "Lock",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            1500,
            None,
        )
        return 0
    except Exception as exc:
        print(f"deshell: cannot lock the screen: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deshell",
        description="A small GTK3 desktop environment for X11 (panel, launcher, "
        "lock screen, desktop icons, notifications and session services).",
    )
    parser.add_argument(
        "--config",
        default=None,
        help=f"config file to load (default: {DEFAULT_PATH})",
    )
    parser.add_argument(
        "--lock",
        action="store_true",
        help="lock the running session and exit",
    )
    parser.add_argument(
        "--dnd",
        choices=("on", "off", "toggle", "status"),
        default=None,
        help="change the Do Not Disturb flag (on, off, toggle or status)",
    )
    parser.add_argument(
        "--screenshot",
        action="store_true",
        help="save a screenshot to ~/Pictures and exit",
    )
    parser.add_argument(
        "--region",
        action="store_true",
        help="with --screenshot: select a region with the mouse",
    )
    parser.add_argument(
        "--delay",
        type=int,
        default=0,
        metavar="SECONDS",
        help="with --screenshot: wait before capturing",
    )
    parser.add_argument(
        "--debug", action="store_true", help="enable verbose logging"
    )
    parser.add_argument(
        "--version", action="version", version=f"deshell {__version__}"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if args.dnd is not None:
        from . import dnd

        if args.dnd == "status":
            state = dnd.is_dnd()
        elif args.dnd == "toggle":
            state = dnd.toggle_dnd()
        else:
            state = dnd.set_dnd(args.dnd == "on")
        print("on" if state else "off")
        return 0

    if args.screenshot:
        from .screenshot import run_cli

        return run_cli(region=args.region, delay=max(0, args.delay))

    if args.lock:
        return request_lock()

    cfg = load_config(args.config)
    try:
        shell = Shell(cfg)
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1
    shell.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
