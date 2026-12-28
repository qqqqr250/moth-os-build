"""Panel system monitor: CPU usage and temperature, with a detail popup.

Reads ``/proc`` and ``/sys`` through :mod:`deshell.systemmon`. The button
shows ``CPU 12% 45°C``; clicking opens a popup with CPU, load average,
temperature, network rates and uptime.
"""

from __future__ import annotations

import logging
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ... import systemmon  # noqa: E402
from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

UPDATE_SECONDS = 2


class System(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("system-button")
        self.set_can_focus(False)
        self.set_tooltip_text("System monitor")

        self._prev_cpu = systemmon.read_cpu_times()
        self._prev_net = systemmon.read_net_bytes()
        self._prev_time = time.monotonic()
        self._cpu: int | None = None
        self._temp: float | None = None
        self._rate: tuple[float, float] | None = None

        self._label = Gtk.Label(label="CPU --")
        self._label.get_style_context().add_class("indicator-value")
        self.add(self._label)

        self._popup = self._build_popup()
        self.connect("clicked", lambda *_: self._toggle())

        self._refresh()
        GLib.timeout_add_seconds(UPDATE_SECONDS, self._poll)

    # -- UI ------------------------------------------------------------

    def _build_popup(self) -> PanelPopup:
        popup = PanelPopup(self, "system-popup")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(250, -1)
        title = Gtk.Label(label="MOTH // SYSTEM")
        title.get_style_context().add_class("popup-title")
        title.set_xalign(0.0)
        card.pack_start(title, False, False, 0)
        self._detail: dict[str, Gtk.Label] = {}
        for key in ("cpu", "load", "temp", "net", "uptime"):
            label = Gtk.Label(label="")
            label.set_xalign(0.0)
            label.get_style_context().add_class("system-detail")
            self._detail[key] = label
            card.pack_start(label, False, False, 0)
        popup.set_card(card)
        card.show_all()
        return popup

    def _toggle(self) -> None:
        if self._popup.is_open:
            self._popup.popdown()
        else:
            self._refresh_details()
            self._popup.popup()

    # -- data ----------------------------------------------------------

    def _poll(self) -> bool:
        self._refresh()
        return True

    def _refresh(self) -> None:
        cur_cpu = systemmon.read_cpu_times()
        self._cpu = systemmon.cpu_percent(self._prev_cpu, cur_cpu)
        if cur_cpu is not None:
            self._prev_cpu = cur_cpu

        now = time.monotonic()
        elapsed = now - self._prev_time
        cur_net = systemmon.read_net_bytes()
        rate = systemmon.net_rate(self._prev_net, cur_net, elapsed)
        if rate is not None:
            self._rate = rate
        if cur_net is not None:
            self._prev_net = cur_net
        self._prev_time = now

        self._temp = systemmon.read_temperature()
        cpu_text = "--" if self._cpu is None else f"{self._cpu}%"
        if self._temp is not None:
            text = f"CPU {cpu_text} {systemmon.format_temp(self._temp)}"
            tip = f"CPU {cpu_text}  ·  {systemmon.format_temp(self._temp)}"
        else:
            text = f"CPU {cpu_text}"
            tip = f"CPU {cpu_text}"
        self._label.set_text(text)
        self.set_tooltip_text(tip)
        if self._popup.is_open:
            self._refresh_details()

    def _refresh_details(self) -> None:
        cpu_text = "--" if self._cpu is None else f"{self._cpu}%"
        self._detail["cpu"].set_text(f"CPU:    {cpu_text}")
        load = systemmon.read_loadavg()
        self._detail["load"].set_text(
            "Load:   " + (" ".join(f"{value:.2f}" for value in load) if load else "--")
        )
        self._detail["temp"].set_text(
            f"Temp:   {systemmon.format_temp(self._temp)}"
        )
        if self._rate is not None:
            rx, tx = self._rate
            self._detail["net"].set_text(
                f"Net:    \u2193 {systemmon.human_rate(rx)}  \u2191 {systemmon.human_rate(tx)}"
            )
        else:
            self._detail["net"].set_text("Net:    --")
        uptime = systemmon.read_uptime()
        self._detail["uptime"].set_text(
            "Uptime: " + (systemmon.format_uptime(uptime) if uptime is not None else "--")
        )
