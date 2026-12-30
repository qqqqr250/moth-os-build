"""Network-aware launcher ordering and offline helpers.

Everything here is pure Python (no GTK) so the parsing and ordering rules can
be tested with fixture text.

Modes:
  online  - a working default route
  weak    - the default route is wireless with low signal quality
  offline - no default route

In ``offline`` mode the launcher hides online-only entries (app store,
browsers) and puts local tools first (Links2, w3m, the MOTH manual). In
``weak`` mode those local tools still come first, while online entries move
to the end of the list instead of disappearing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

MODE_ONLINE = "online"
MODE_WEAK = "weak"
MODE_OFFLINE = "offline"

ROUTE_PATH = "/proc/net/route"
WIRELESS_PATH = "/proc/net/wireless"

# /proc/net/wireless link quality is usually 0..70 on cfg80211 drivers.
# Below half of that is treated as a weak connection.
WEAK_QUALITY = 35.0

# Desktop IDs that are useful without a network and get top billing when the
# connection is missing or weak.
OFFLINE_PRIORITY_IDS = frozenset(
    {
        "moth-manual.desktop",
        "moth-links2.desktop",
        "moth-w3m.desktop",
        "links2.desktop",
        "w3m.desktop",
    }
)
OFFLINE_PRIORITY_EXECS = frozenset({"links2", "xlinks2", "w3m"})

# Entries that are useless (or nearly so) without a network.
ONLINE_ENTRY_IDS = frozenset(
    {
        "moth-store.desktop",
        "helium.desktop",
        "firefox.desktop",
        "firefox-esr.desktop",
    }
)
ONLINE_EXEC_NAMES = frozenset(
    {
        "moth-store",
        "helium",
        "firefox",
        "firefox-esr",
        "chromium",
        "chromium-browser",
    }
)
ONLINE_CATEGORIES = frozenset(
    {"WebBrowser", "Network", "Feed", "Chat", "FileTransfer", "RemoteAccess"}
)


@dataclass(frozen=True)
class EntryMeta:
    key: str
    name: str
    online: bool = False
    priority: bool = False


def parse_default_routes(route_text: str) -> list[str]:
    """Interfaces that currently have an IPv4 default route, via /proc/net/route."""
    ifaces: list[str] = []
    for line in route_text.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 8:
            continue
        iface, destination, _gateway, flags, _ref, _use, _metric, mask = parts[:8]
        if destination != "00000000" or mask != "00000000":
            continue
        try:
            up = bool(int(flags, 16) & 0x1)
        except ValueError:
            continue
        if up and iface not in ifaces:
            ifaces.append(iface)
    return ifaces


def parse_wireless_quality(text: str) -> dict[str, float]:
    """Map wireless interface name to link quality from /proc/net/wireless."""
    out: dict[str, float] = {}
    lines = text.splitlines()
    if len(lines) < 3:
        return out
    for line in lines[2:]:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        cols = rest.split()
        if len(cols) < 2:
            continue
        try:
            quality = float(cols[1].rstrip("."))
        except ValueError:
            continue
        out[name.strip()] = quality
    return out


def mode_from_text(route_text: str, wireless_text: str) -> str:
    routes = parse_default_routes(route_text)
    if not routes:
        return MODE_OFFLINE
    quality = parse_wireless_quality(wireless_text)
    wifi_routes = [name for name in routes if name in quality]
    # Only call it weak when every default route is a weak wireless link; a
    # wired default route next to a weak wifi card should stay online.
    if wifi_routes and len(wifi_routes) == len(routes):
        if max(quality[name] for name in wifi_routes) < WEAK_QUALITY:
            return MODE_WEAK
    return MODE_ONLINE


def detect_mode(
    route_path: str = ROUTE_PATH, wireless_path: str = WIRELESS_PATH
) -> str:
    try:
        with open(route_path, encoding="utf-8", errors="replace") as fh:
            route_text = fh.read()
    except OSError:
        # No routing table to read (or not Linux): behave as online so the
        # launcher never hides applications unnecessarily.
        return MODE_ONLINE
    try:
        with open(wireless_path, encoding="utf-8", errors="replace") as fh:
            wireless_text = fh.read()
    except OSError:
        wireless_text = ""
    return mode_from_text(route_text, wireless_text)


def arrange(metas: list[EntryMeta], mode: str) -> tuple[list[str], list[str]]:
    """Return ``(visible_keys, hidden_keys)`` for the launcher in ``mode``."""
    ordered = sorted(metas, key=lambda m: (m.name.casefold(), m.key))
    if mode == MODE_OFFLINE:
        visible = [m.key for m in ordered if m.priority]
        visible += [m.key for m in ordered if not m.online and not m.priority]
        hidden = [m.key for m in ordered if m.online]
        return visible, hidden
    if mode == MODE_WEAK:
        visible = [m.key for m in ordered if m.priority]
        visible += [m.key for m in ordered if not m.online and not m.priority]
        visible += [m.key for m in ordered if m.online]
        return visible, []
    return [m.key for m in ordered], []


def exec_basename(commandline: str) -> str:
    if not commandline:
        return ""
    first = commandline.strip().split()[0] if commandline.strip() else ""
    first = first.strip("\"'")
    return os.path.basename(first)


def entry_flags(
    app_id: str, categories: list[str] | tuple[str, ...], commandline: str = ""
) -> tuple[bool, bool]:
    """Return ``(online, offline_priority)`` for one application entry."""
    exec_name = exec_basename(commandline)
    if app_id in OFFLINE_PRIORITY_IDS or exec_name in OFFLINE_PRIORITY_EXECS:
        return False, True
    if app_id in ONLINE_ENTRY_IDS or exec_name in ONLINE_EXEC_NAMES:
        return True, False
    if set(categories) & ONLINE_CATEGORIES:
        return True, False
    return False, False


def mode_label(mode: str) -> str:
    if mode == MODE_OFFLINE:
        return "OFFLINE"
    if mode == MODE_WEAK:
        return "WEAK"
    return "ONLINE"


def header_text(width: int, height: int, clock: str, mode: str) -> str:
    return f"MOTH // {int(width)}x{int(height)} // {clock} // {mode_label(mode)}"


def mode_hint(mode: str) -> str:
    if mode == MODE_OFFLINE:
        return (
            "Offline: online apps are hidden. Links2, w3m and the MOTH "
            "manual are at the top."
        )
    if mode == MODE_WEAK:
        return (
            "Weak network: local tools (Links2, w3m, MOTH manual) come "
            "first; browsers and the app store are at the end."
        )
    return ""


# -- NetworkManager device state -------------------------------------------


def split_terse(line: str) -> list[str]:
    """Split one ``nmcli -t`` line, honouring backslash-escaped separators."""
    fields: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            fields.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    fields.append("".join(cur))
    return fields


def parse_nmcli_devices(text: str) -> list[dict[str, str]]:
    """Parse ``nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device status``."""
    devices: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = split_terse(line)
        if len(fields) < 3:
            continue
        devices.append(
            {
                "device": fields[0],
                "type": fields[1],
                "state": fields[2],
                "connection": fields[3] if len(fields) > 3 else "",
            }
        )
    return devices


def summarize_devices(devices: list[dict[str, str]]) -> tuple[str, str, str]:
    """Return ``(kind, label, detail)`` for the panel indicator.

    kind is one of ``wifi``, ``wired``, ``online`` or ``offline``. A connected
    Wi-Fi device wins over wired so a laptop with a docked cable still shows
    the wireless network name it is using; wired wins when Wi-Fi is absent or
    disconnected.
    """
    wifi = [
        d
        for d in devices
        if d["type"].startswith("wifi") and d["state"] == "connected"
    ]
    if wifi:
        d = wifi[0]
        name = d["connection"] or "Wi-Fi"
        return "wifi", name, f"{d['device']}: {name}"
    wired = [
        d
        for d in devices
        if d["type"] in ("ethernet", "802-3-ethernet") and d["state"] == "connected"
    ]
    if wired:
        d = wired[0]
        return "wired", "Wired", f"{d['device']}: {d['connection'] or 'connected'}"
    for d in devices:
        if d["type"] != "loopback" and d["state"] == "connected":
            return "online", "Online", f"{d['device']}: {d['connection'] or 'connected'}"
    return "offline", "OFFLINE", "No active network connection"


def indicator_text(label: str, limit: int = 14) -> str:
    """Shorten a long SSID for the 34px panel without cutting mid-word blindly."""
    if len(label) <= limit:
        return label
    return label[: limit - 1].rstrip() + "…"
