"""Launcher command palette (``>wifi``, ``>ssh``, ``>ram`` ...).

Pure data and helpers; the launcher turns each Command into a row and the
shell executes the action. Keeping the table here makes the palette testable
and easy to extend.
"""

from __future__ import annotations

from dataclasses import dataclass

XTERM = "/usr/bin/xterm"
XTERM_FONT = ("-fa", "Monospace", "-fs", "11")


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
        "Open port 22 in the firewall and start sshd (asks for authorisation)",
        "ssh",
        "sshd remote login shell server",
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
        "OldDeb control center",
        "Full-screen dashboard: CPU architecture, zram, firewall, persistence",
        "status",
        "olddeb dashboard tui monitor firewall persist",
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
        "presets",
        "Hardware revival presets",
        "List package sets for rescue, writing/retro-dev and home LAN work",
        "presets",
        "preset rescue writer lan packages install",
    ),
)

HINT = ">wifi  >ssh  >ram  >status  >firewall  >persist  >presets"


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
    needle = query.strip().casefold()
    if not needle:
        return list(COMMANDS)
    scored: list[tuple[int, str, Command]] = []
    for cmd in COMMANDS:
        score = _score(cmd, needle)
        if score is not None:
            scored.append((score, cmd.name, cmd))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]


def argv_for(action: str) -> list[str] | None:
    """Command line for a palette action, or None when the shell handles it."""
    if action == "wifi":
        return ["/usr/bin/olddeb-settings", "wifi"]
    if action == "ssh":
        return ["pkexec", "/usr/bin/olddeb", "ssh", "on"]
    if action == "ram":
        return [
            XTERM,
            "-hold",
            *XTERM_FONT,
            "-T",
            "OldDeb memory",
            "-e",
            "/usr/bin/olddeb",
            "mem",
            "show",
        ]
    if action == "status":
        return [XTERM, *XTERM_FONT, "-T", "OldDeb control center", "-e", "/usr/bin/olddeb"]
    if action == "firewall":
        return [
            XTERM,
            "-hold",
            *XTERM_FONT,
            "-T",
            "OldDeb firewall",
            "-e",
            "/usr/bin/olddeb",
            "firewall",
            "list",
        ]
    if action == "persist":
        return [
            XTERM,
            *XTERM_FONT,
            "-T",
            "OldDeb persistence",
            "-e",
            "pkexec",
            "/usr/bin/olddeb",
            "persist-setup",
        ]
    if action == "presets":
        return [
            XTERM,
            "-hold",
            *XTERM_FONT,
            "-T",
            "OldDeb presets",
            "-e",
            "/usr/bin/olddeb",
            "preset",
            "list",
        ]
    return None
