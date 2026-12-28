"""On-screen display for the volume and brightness keys.

A small override-redirect card near the bottom centre of the primary monitor
that shows the new level for a moment. It never takes focus, so pressing a
media key while typing keeps the keyboard in the application.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

log = logging.getLogger(__name__)


def _pick_icon(*candidates: str) -> str:
    theme = Gtk.IconTheme.get_default()
    for name in candidates:
        if theme is not None and theme.has_icon(name):
            return name
    return candidates[0]


class Osd(Gtk.Window):
    def __init__(self, bottom_offset: int = 0) -> None:
        super().__init__(type=Gtk.WindowType.POPUP)
        self._bottom_offset = bottom_offset
        self._hide_id: int | None = None
        self.set_name("osd")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)

        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        card.get_style_context().add_class("osd-card")

        self._icon = Gtk.Image.new_from_icon_name(
            "audio-volume-medium-symbolic", Gtk.IconSize.DIALOG
        )
        self._icon.set_pixel_size(40)

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._label = Gtk.Label(label="")
        self._label.get_style_context().add_class("osd-label")
        self._label.set_xalign(0.0)
        self._bar = Gtk.ProgressBar()
        self._bar.set_size_request(190, -1)
        self._bar.set_show_text(False)
        text.pack_start(self._label, False, False, 0)
        text.pack_start(self._bar, False, False, 0)

        card.pack_start(self._icon, False, False, 0)
        card.pack_start(text, True, True, 0)
        self.add(card)
        card.show_all()

    # -- placement -----------------------------------------------------

    def _place(self) -> None:
        geo = self.get_screen().get_monitor_geometry(0)
        _, natural = self.get_preferred_size()
        width = max(natural.width, 270)
        height = max(natural.height, 72)
        x = geo.x + (geo.width - width) // 2
        y = geo.y + geo.height - height - 110 - self._bottom_offset
        self.resize(width, height)
        self.move(max(geo.x, x), max(geo.y, y))

    # -- showing -------------------------------------------------------

    def _show(
        self,
        icon: str,
        text: str,
        fraction: float | None,
        timeout_ms: int = 1600,
    ) -> None:
        self._icon.set_from_icon_name(icon, Gtk.IconSize.DIALOG)
        self._icon.set_pixel_size(40)
        self._label.set_text(text)
        if fraction is None:
            self._bar.hide()
        else:
            self._bar.show()
            self._bar.set_fraction(max(0.0, min(1.0, fraction)))
        self.show_all()
        if fraction is None:
            self._bar.hide()
        self._place()
        self.raise_()
        if self._hide_id is not None:
            GLib.source_remove(self._hide_id)
        self._hide_id = GLib.timeout_add(timeout_ms, self._hide)

    def _hide(self) -> bool:
        self._hide_id = None
        self.hide()
        return False

    # -- public API ----------------------------------------------------

    def show_volume(self, percent: int, muted: bool = False) -> None:
        if muted or percent <= 0:
            icon = "audio-volume-muted-symbolic"
        elif percent < 34:
            icon = "audio-volume-low-symbolic"
        elif percent < 67:
            icon = "audio-volume-medium-symbolic"
        else:
            icon = "audio-volume-high-symbolic"
        label = f"Volume muted ({percent}%)" if muted else f"Volume {percent}%"
        self._show(icon, label, percent / 100.0)

    def show_brightness(self, percent: int) -> None:
        icon = _pick_icon(
            "display-brightness-symbolic", "video-display-symbolic"
        )
        self._show(icon, f"Brightness {percent}%", percent / 100.0)

    def show_text(self, icon: str, text: str) -> None:
        self._show(icon, text, None, 2200)
