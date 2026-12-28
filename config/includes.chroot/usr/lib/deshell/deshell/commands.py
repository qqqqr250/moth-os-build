"""Launcher command palette (``>wifi``, ``>ssh 30m``, ``>ram``, ``>dim`` ...).

Pure data and helpers; the launcher turns each Command into a row and the
shell executes the action. Keeping the table here makes the palette testable
and easy to extend. Some actions take arguments after the command word, e.g.
``>ssh 30m`` (temporary allow), ``>ssh off``, ``>dim on|off|toggle`` and
``>cocoon init``.
"""

from __future__ import annotations

from dataclasses import dataclass

MOTHCTL = "/usr/bin/mothctl"
MOTH_SETTINGS = "/usr/bin/moth-settings"
DESHELL = "/usr/bin/deshell"
XTERM = "/usr/bin/xterm"
XTERM_FONT = ("-fa", "Monospace", "-fs", "11")

DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
DIM_ACTIONS = ("on", "off", "toggle", "status")


@dataclass(frozen=True)
class Command:
    name: str
    title: str
    detail: str
    action: str
    keywords: str = ""


COMMANDS: tuple[Command, ...] = (
    Command(
        "wifi",
        "Wi-Fi networks",
        "Scan and connect to a wireless network (opens Settings - Network)",
        "wifi",
        "network wireless internet wlan",
    ),
    Command(
        "ssh",
        "Allow SSH",
        "Open port 22 and start sshd; add a duration (30m) or 'off' to close",
        "ssh",
        "sshd remote login shell server temporary timer",
    ),
    Command(
        "ram",
        "Memory pressure",
        "Top memory processes and free page cache",
        "ram",
        "memory zram free cache oom processes",
    ),
    Command(
        "status",
        "MOTH control center",
        "Full-screen dashboard: CPU architecture, zram, firewall, persistence",
        "status",
        "mothctl dashboard tui monitor firewall persist",
    ),
    Command(
        "firewall",
        "Firewall rules",
        "Show the default-deny firewall state, persistent and temporary rules",
        "firewall",
        "fw ports nftables allowed temporary",
    ),
    Command(
        "persist",
        "Live persistence",
        "Format a USB stick or spare partition to keep changes across reboots",
        "persist",
        "persistence usb save live storage",
    ),
    Command(
        "cocoon",
        "Grow live persistence",
        "Wrap a USB stick or partition as the persistence medium (cocoon init)",
        "cocoon",
        "persistence persist cocoon usb save live storage grow init",
    ),
    Command(
        "lamp",
        "Home LAN node",
        "Apply the 'lan' preset: SSH, Samba sharing, CUPS printing, mDNS, rsync",
        "lamp",
        "lan preset home network samba cups printer mdns rsync",
    ),
    Command(
        "dim",
        "Dim / Low-Power mode",
        "Low-glare palette and slower background updates (dim on|off|toggle)",
        "dim",
        "low power low-power battery night brightness glare dark toggle screen",
    ),
    Command(
        "presets",
        "Hardware revival presets",
        "List package sets for rescue, writing/retro-dev and home LAN work",
        "presets",
        "preset rescue writer lan packages install",
    ),
    Command(
        "lock",
        "Lock screen",
        "Lock the session now (PAM password to unlock)",
        "lock",
        "lock screen session away",
    ),
    Command(
        "dnd",
        "Do Not Disturb",
        "Silence notification toasts; notifications still go to the centre (dnd on|off|toggle)",
        "dnd",
        "notifications silence mute focus dnd",
    ),
    Command(
        "shot",
        "Screenshot",
        "Save a screenshot to Pictures; add 'region' to select an area (shot [region])",
        "shot",
        "screenshot capture screen grab print region",
    ),
)

HINT = (
    ">wifi  >ssh 30m|off  >ram  >status  >firewall  >persist  >cocoon  "
    ">lamp  >dim  >presets  >lock  >dnd  >shot"
)


def split_query(query: str) -> tuple[str, tuple[str, ...]]:
    """Split a palette query into its command word and trailing arguments."""
    parts = query.strip().split()
    if not parts:
        return "", ()
    return parts[0], tuple(parts[1:])


def _score(cmd: Command, needle: str) -> int | None:
    name = cmd.name.casefold()
    if name == needle:
        return 0
    if name.startswith(needle):
        return 1
    if needle in name:
        return 2
    if needle in cmd.title.casefold():
        return 3
    haystack = f"{cmd.detail} {cmd.keywords}".casefold()
    if needle in haystack:
        return 4
    return None


def match(query: str) -> list[Command]:
    """Rank commands by the first word of ``query``; arguments are ignored."""
    head, _args = split_query(query)
    needle = head.casefold()
    if not needle:
        return list(COMMANDS)
    scored: list[tuple[int, str, Command]] = []
    for cmd in COMMANDS:
        score = _score(cmd, needle)
        if score is not None:
            scored.append((score, cmd.name, cmd))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]


def _valid_duration(text: str) -> bool:
    """Mirror mothctl's duration parser: 30m, 2h, 1h30m, 90s or bare seconds."""
    if not text:
        return False
    if text.isdigit():
        return int(text) > 0
    total = 0
    digits = ""
    for ch in text:
        if ch.isdigit():
            digits += ch
        elif ch.lower() in DURATION_UNITS:
            if not digits:
                return False
            total += int(digits) * DURATION_UNITS[ch.lower()]
            digits = ""
        else:
            return False
    if digits:
        total += int(digits)
    return total > 0


def _xterm(title: str, *argv: str, hold: bool = False) -> list[str]:
    cmd = [XTERM]
    if hold:
        cmd.append("-hold")
    cmd.extend([*XTERM_FONT, "-T", title, "-e", *argv])
    return cmd


def _ssh_argv(args: tuple[str, ...]) -> list[str] | None:
    if not args or args == ("on",):
        return ["pkexec", MOTHCTL, "ssh", "on"]
    if args == ("off",):
        return ["pkexec", MOTHCTL, "ssh", "off"]
    if args == ("status",):
        return _xterm("MOTH SSH", MOTHCTL, "ssh", "status", hold=True)
    duration: str | None = None
    if len(args) == 1:
        duration = args[0]
    elif len(args) == 2 and args[0] == "on":
        duration = args[1]
    elif len(args) == 2 and args[0] in ("--temp", "-t"):
        duration = args[1]
    if duration is not None and _valid_duration(duration):
        return ["pkexec", MOTHCTL, "ssh", "on", "--temp", duration]
    return None


def _cocoon_argv(args: tuple[str, ...]) -> list[str] | None:
    if args == ():
        tail: list[str] = []
    elif args[0] == "init":
        tail = ["init", *args[1:]]
    elif all(a.startswith("-") for a in args):
        tail = list(args)
    else:
        return None
    if any(not a.startswith("-") and a != "init" for a in tail):
        return None
    return _xterm("MOTH cocoon", "pkexec", MOTHCTL, "cocoon", *tail)


def _lamp_argv(args: tuple[str, ...]) -> list[str] | None:
    dry = bool(args) and all(a in ("--dry-run", "-n") for a in args)
    if args and not dry:
        return None
    if dry:
        return _xterm("MOTH lamp (LAN preset)", MOTHCTL, "lamp", "--dry-run", hold=True)
    return _xterm(
        "MOTH lamp (LAN preset)", "pkexec", MOTHCTL, "lamp", hold=True
    )


def argv_for(action: str, args: tuple[str, ...] | list[str] = ()) -> list[str] | None:
    """Command line for a palette action plus its arguments, or None when the
    arguments are not valid for that action."""
    argv = tuple(str(a) for a in args)
    if action == "wifi":
        return [MOTH_SETTINGS, "wifi"] if not argv else None
    if action == "ssh":
        return _ssh_argv(argv)
    if action == "ram":
        if argv:
            return None
        return _xterm("MOTH memory", MOTHCTL, "mem", "show", hold=True)
    if action == "status":
        if argv:
            return None
        return _xterm("MOTH control center", MOTHCTL)
    if action == "firewall":
        if argv and argv[0] not in ("list", "status", "show"):
            return None
        return _xterm("MOTH firewall", MOTHCTL, "firewall", "list", hold=True)
    if action == "persist":
        if argv:
            return None
        return _xterm("MOTH persistence", "pkexec", MOTHCTL, "persist-setup")
    if action == "cocoon":
        return _cocoon_argv(argv)
    if action == "lamp":
        return _lamp_argv(argv)
    if action == "dim":
        if not argv:
            return [MOTHCTL, "dim", "toggle"]
        if len(argv) == 1 and argv[0] in DIM_ACTIONS:
            return [MOTHCTL, "dim", argv[0]]
        return None
    if action == "presets":
        if argv and argv[0] not in ("list", "ls"):
            return None
        return _xterm("MOTH presets", MOTHCTL, "preset", "list", hold=True)
    if action == "lock":
        if argv:
            return None
        return [DESHELL, "--lock"]
    if action == "dnd":
        if not argv:
            return [DESHELL, "--dnd", "toggle"]
        if len(argv) == 1 and argv[0] in ("on", "off", "toggle", "status"):
            return [DESHELL, "--dnd", argv[0]]
        return None
    if action == "shot":
        if not argv:
            return [DESHELL, "--screenshot"]
        if argv == ("region",):
            return [DESHELL, "--screenshot", "--region"]
        return None
    return None
