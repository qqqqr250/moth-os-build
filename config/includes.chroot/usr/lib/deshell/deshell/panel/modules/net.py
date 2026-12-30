"""Panel network indicator.

Shows the active Wi-Fi SSID or ``Wired``; turns into ``OFFLINE`` when nothing
is connected. Clicking opens a popup with the NetworkManager device summary
and buttons for Settings → Network and the ``nmtui`` text interface, so a
fresh live session with no network has an obvious way to connect.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ... import netmode  # noqa: E402
from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

UPDATE_SECONDS = 4
MOTH_SETTINGS = "/usr/bin/moth-settings"
XTERM = "/usr/bin/xterm"
NMCLI = "nmcli"

ICONS = {
    "wifi": "network-wireless-signal-excellent-symbolic",
    "wired": "network-wired-symbolic",
    "online": "network-wired-symbolic",
    "offline": "network-offline-symbolic",
}


def read_devices() -> list[dict[str, str]]:
    if shutil.which(NMCLI) is None:
        return []
    try:
        proc = subprocess.run(
            [
                NMCLI,
                "-t",
                "-f",
                "DEVICE,TYPE,STATE,CONNECTION",
                "device",
                "status",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    return netmode.parse_nmcli_devices(proc.stdout)


def settings_argv() -> list[str] | None:
    """Command that opens a graphical network settings window, if available."""
    if os.path.exists(MOTH_SETTINGS):
        return [MOTH_SETTINGS, "wifi"]
    if shutil.which("nm-connection-editor"):
        return ["nm-connection-editor"]
    return None


def nmtui_argv() -> list[str] | None:
    """Command that opens nmtui in a terminal, if both are available."""
    if shutil.which(XTERM) and shutil.which("nmtui"):
        return [XTERM, "-T", "MOTH Network", "-e", "nmtui"]
    return None


def connection_state() -> tuple[str, str, str]:
    devices = read_devices()
    if devices:
        return netmode.summarize_devices(devices)
    # No NetworkManager output (old image, or NM restarting): fall back to the
    # kernel routing table so the panel still shows something sensible.
    mode = netmode.detect_mode()
    if mode == netmode.MODE_OFFLINE:
        return "offline", "OFFLINE", "No active network connection"
    if mode == netmode.MODE_WEAK:
        return "online", "WEAK", "Weak wireless link"
    return "online", "ONLINE", "Connected"


class Net(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("net-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Network")

        self._kind = "offline"
        self._popup = self._build_popup()

        self._icon = Gtk.Image.new_from_icon_name(
            ICONS["offline"], Gtk.IconSize.MENU
        )
        self._label = Gtk.Label(label="OFFLINE")
        self._label.get_style_context().add_class("indicator-value")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        box.pack_start(self._icon, False, False, 0)
        box.pack_start(self._label, False, False, 0)
        self.add(box)

        self.connect("clicked", lambda *_: self._toggle())
        self._refresh()
        GLib.timeout_add_seconds(UPDATE_SECONDS, self._poll)

    # -- popup ---------------------------------------------------------

    def _build_popup(self) -> PanelPopup:
        popup = PanelPopup(self, "net-popup")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(300, -1)

        title = Gtk.Label(label="MOTH // NETWORK")
        title.get_style_context().add_class("popup-title")
        title.set_xalign(0.0)
        card.pack_start(title, False, False, 0)

        self._summary = Gtk.Label(label="")
        self._summary.get_style_context().add_class("indicator-value")
        self._summary.set_xalign(0.0)
        card.pack_start(self._summary, False, False, 0)

        self._details = Gtk.Label(label="")
        self._details.set_xalign(0.0)
        self._details.set_line_wrap(True)
        self._details.set_max_width_chars(40)
        self._details.get_style_context().add_class("dim-label")
        card.pack_start(self._details, False, False, 0)

        actions = []
        if settings_argv() is not None:
            actions.append(("Network settings", self._open_settings))
        if nmtui_argv() is not None:
            actions.append(("Wi-Fi setup (nmtui)", self._open_nmtui))
        for label, callback in actions:
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _b, cb=callback: cb())
            card.pack_start(button, False, False, 0)

        popup.set_card(card)
        card.show_all()
        return popup

    def _toggle(self) -> None:
        if self._popup.is_open:
            self._popup.popdown()
        else:
            self._refresh_details()
            self._popup.popup()

    def _open_settings(self) -> None:
        self._popup.popdown()
        argv = settings_argv()
        if argv is not None:
            self._spawn(argv)

    def _open_nmtui(self) -> None:
        self._popup.popdown()
        argv = nmtui_argv()
        if argv is not None:
            self._spawn(argv)

    @staticmethod
    def _spawn(argv: list[str]) -> None:
        try:
            subprocess.Popen(
                argv,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            log.debug("could not launch %s", argv, exc_info=True)

    # -- data ----------------------------------------------------------

    def _poll(self) -> bool:
        self._refresh()
        return True

    def _refresh(self) -> None:
        kind, label, detail = connection_state()
        self._kind = kind
        text = "OFFLINE" if kind == "offline" else netmode.indicator_text(label)
        self._icon.set_from_icon_name(ICONS.get(kind, ICONS["offline"]), Gtk.IconSize.MENU)
        self._label.set_text(text)
        self.set_tooltip_text(f"Network: {detail}")
        if self._popup.is_open:
            self._refresh_details()

    def _refresh_details(self) -> None:
        kind, label, detail = connection_state()
        devices = read_devices()
        if kind == "offline":
            self._summary.set_text("Not connected")
            lines = ["No active connection. Open Network settings to scan Wi-Fi."]
        else:
            self._summary.set_text(label if kind == "wifi" else detail)
            lines = []
            for d in devices:
                if d["type"] == "loopback":
                    continue
                state = d["state"]
                if state == "connected":
                    state = "connected" + (
                        f" ({d['connection']})" if d["connection"] else ""
                    )
                lines.append(f"{d['device']} [{d['type']}]: {state}")
            if not lines:
                lines.append(detail)
        self._details.set_text("\n".join(lines))
