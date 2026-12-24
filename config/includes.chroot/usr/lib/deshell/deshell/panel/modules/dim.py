"""Panel Dim / Low-Power mode toggle.

Shows a small ``dim`` pill; when active it reads ``DIM`` in the accent colour
and adds the ``dim`` style class to the panel itself (darker bar, muted
indicators, no glow). Clicking toggles the shared flag through
:mod:`deshell.lowpower`; a 2-second poll picks up changes made with
``mothctl dim`` or the ``>dim`` command palette entry.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ... import lowpower  # noqa: E402

log = logging.getLogger(__name__)

UPDATE_SECONDS = 2


class Dim(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self._panel = panel
        self._on = False
        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("dim-button")
        self.set_can_focus(False)
        self.set_tooltip_text(
            "Dim / Low-Power mode: low-glare palette and slower background updates"
        )
        self.set_no_show_all(True)

        self._label = Gtk.Label(label="dim")
        self._label.get_style_context().add_class("indicator-value")
        self.add(self._label)

        self.connect("clicked", self._on_clicked)
        self._paint(lowpower.is_dim())
        GLib.timeout_add_seconds(UPDATE_SECONDS, self._poll)

    def _paint(self, on: bool) -> None:
        self._on = bool(on)
        self._label.set_text("DIM" if on else "dim")
        ctx = self.get_style_context()
        if on:
            ctx.add_class("dim-on")
        else:
            ctx.remove_class("dim-on")
        panel_ctx = self._panel.get_style_context()
        if on:
            panel_ctx.add_class("dim")
        else:
            panel_ctx.remove_class("dim")

    def _poll(self) -> bool:
        try:
            current = lowpower.is_dim()
        except Exception:
            log.exception("could not read dim state")
            return True
        if current != self._on:
            self._paint(current)
        return True

    def _on_clicked(self, *_args) -> None:
        self._paint(lowpower.toggle_dim())
