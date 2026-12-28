"""Panel notification centre button.

Shows a bell with the number of entries in the notification history, or an
amber ``DND`` pill while Do Not Disturb is on. Clicking opens a popup with
the history (click an entry to invoke its default action, × to dismiss) and
buttons for Do Not Disturb and Clear.
"""

from __future__ import annotations

import logging
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from ... import dnd  # noqa: E402
from ...notifications import load_icon  # noqa: E402
from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

POLL_SECONDS = 2


class NotifyButton(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self._panel = panel
        self._dnd_shown = False
        self._count_shown: int | None = None
        self._popup: PanelPopup | None = None
        self._rows_box: Gtk.Box | None = None
        self._empty: Gtk.Label | None = None
        self._dnd_button: Gtk.Button | None = None

        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("notify-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Notifications")

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._icon = Gtk.Image.new_from_icon_name(
            "preferences-system-notifications-symbolic", Gtk.IconSize.MENU
        )
        self._label = Gtk.Label(label="")
        self._label.get_style_context().add_class("indicator-value")
        content.pack_start(self._icon, False, False, 0)
        content.pack_start(self._label, False, False, 0)
        self.add(content)

        self.connect("clicked", lambda *_: self._toggle())
        self._paint()
        GLib.timeout_add_seconds(POLL_SECONDS, self._poll)

    @property
    def _center(self):
        return getattr(self._panel, "notification_center", None)

    # -- indicator -----------------------------------------------------

    def _poll(self) -> bool:
        self._paint()
        return True

    def _paint(self) -> None:
        dnd_on = dnd.is_dnd()
        center = self._center
        count = len(center.entries) if center is not None else 0
        if dnd_on == self._dnd_shown and count == self._count_shown:
            return
        self._dnd_shown = dnd_on
        self._count_shown = count
        ctx = self.get_style_context()
        if dnd_on:
            ctx.add_class("dnd-on")
            self._icon.set_from_icon_name(
                "notifications-disabled-symbolic", Gtk.IconSize.MENU
            )
            self._label.set_text("DND")
            self.set_tooltip_text("Do Not Disturb is on")
        else:
            ctx.remove_class("dnd-on")
            self._icon.set_from_icon_name(
                "preferences-system-notifications-symbolic", Gtk.IconSize.MENU
            )
            self._label.set_text(str(count) if count else "")
            self.set_tooltip_text(
                f"{count} notification(s)" if count else "Notifications"
            )

    def refresh(self) -> None:
        """Called when the notification history or DND state changes."""
        self._paint()
        if self._popup is not None and self._popup.is_open:
            self._fill_popup()

    # -- popup ---------------------------------------------------------

    def _build_popup(self) -> PanelPopup:
        popup = PanelPopup(self, "notify-popup")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(340, -1)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title = Gtk.Label(label="MOTH // NOTIFICATIONS")
        title.get_style_context().add_class("popup-title")
        title.set_xalign(0.0)
        self._dnd_button = Gtk.Button(label="DND")
        self._dnd_button.set_relief(Gtk.ReliefStyle.NONE)
        self._dnd_button.set_can_focus(False)
        self._dnd_button.get_style_context().add_class("popup-button")
        self._dnd_button.set_tooltip_text("Do Not Disturb: silence toasts")
        self._dnd_button.connect("clicked", lambda *_: self._toggle_dnd())
        clear = Gtk.Button(label="Clear")
        clear.set_relief(Gtk.ReliefStyle.NONE)
        clear.set_can_focus(False)
        clear.get_style_context().add_class("popup-button")
        clear.connect("clicked", lambda *_: self._clear())
        header.pack_start(title, True, True, 0)
        header.pack_end(clear, False, False, 0)
        header.pack_end(self._dnd_button, False, False, 0)
        card.pack_start(header, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(320, 300)
        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        scroller.add(self._rows_box)
        card.pack_start(scroller, True, True, 0)

        self._empty = Gtk.Label(label="No notifications")
        self._empty.get_style_context().add_class("launcher-empty")
        card.pack_start(self._empty, False, False, 0)

        popup.set_card(card)
        card.show_all()
        return popup

    def _toggle(self) -> None:
        if self._popup is None:
            self._popup = self._build_popup()
        if self._popup.is_open:
            self._popup.popdown()
            return
        self._fill_popup()
        self._popup.popup()

    def _fill_popup(self) -> None:
        if self._rows_box is None:
            return
        for child in self._rows_box.get_children():
            self._rows_box.remove(child)
            child.destroy()
        center = self._center
        entries = list(center.entries) if center is not None else []
        dnd_on = dnd.is_dnd()
        if self._dnd_button is not None:
            ctx = self._dnd_button.get_style_context()
            if dnd_on:
                ctx.add_class("dnd-on")
            else:
                ctx.remove_class("dnd-on")
        for entry in entries:
            self._rows_box.pack_start(self._make_row(entry), False, False, 0)
        self._rows_box.show_all()
        if self._empty is not None:
            self._empty.set_visible(not entries)

    def _make_row(self, entry) -> Gtk.Widget:
        row = Gtk.Button()
        row.set_relief(Gtk.ReliefStyle.NONE)
        row.set_can_focus(False)
        row.get_style_context().add_class("notify-row")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        image = load_icon(entry, 20)
        if image is not None:
            top.pack_start(Gtk.Image.new_from_pixbuf(image), False, False, 0)
        app = Gtk.Label(label=entry.app_name or "Notification")
        app.get_style_context().add_class("notify-app")
        app.set_xalign(0.0)
        app.set_ellipsize(Pango.EllipsizeMode.END)
        when = Gtk.Label(label=time.strftime("%H:%M", time.localtime(entry.timestamp)))
        when.get_style_context().add_class("notify-time")
        close = Gtk.Button(label="\u00d7")
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.set_can_focus(False)
        close.get_style_context().add_class("notify-close")
        close.set_tooltip_text("Dismiss")
        close.connect("clicked", lambda *_a, nid=entry.id: self._dismiss(nid))
        top.pack_start(app, True, True, 0)
        top.pack_start(when, False, False, 0)
        top.pack_start(close, False, False, 0)
        box.pack_start(top, False, False, 0)

        summary = Gtk.Label(label=entry.summary or "")
        summary.get_style_context().add_class("notify-summary")
        summary.set_xalign(0.0)
        summary.set_ellipsize(Pango.EllipsizeMode.END)
        box.pack_start(summary, False, False, 0)
        if entry.body:
            body = Gtk.Label(label=" ".join(entry.body.split()))
            body.get_style_context().add_class("notify-body")
            body.set_xalign(0.0)
            body.set_ellipsize(Pango.EllipsizeMode.END)
            body.set_max_width_chars(40)
            box.pack_start(body, False, False, 0)

        row.add(box)
        row.connect("clicked", lambda *_a, nid=entry.id: self._activate(nid))
        return row

    # -- actions -------------------------------------------------------

    def _activate(self, nid: int) -> None:
        center = self._center
        if center is not None:
            center.activate(nid)
        if self._popup is not None and self._popup.is_open:
            self._fill_popup()

    def _dismiss(self, nid: int) -> None:
        center = self._center
        if center is not None:
            center.dismiss(nid)
        if self._popup is not None and self._popup.is_open:
            self._fill_popup()

    def _clear(self) -> None:
        center = self._center
        if center is not None:
            center.clear()
        if self._popup is not None and self._popup.is_open:
            self._fill_popup()

    def _toggle_dnd(self) -> None:
        dnd.toggle_dnd()
        self.refresh()
