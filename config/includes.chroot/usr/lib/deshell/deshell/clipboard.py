"""Clipboard history and picker.

Tracks text copied to the X11 clipboard while the shell runs (the clipboard's
``owner-change`` signal), keeps the last entries in memory and shows a picker
on the clipboard hotkey: choose an entry to put it back on the clipboard.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

log = logging.getLogger(__name__)

MAX_ENTRIES = 30


class ClipboardHistory:
    def __init__(self, max_entries: int = MAX_ENTRIES) -> None:
        self.max_entries = max(1, int(max_entries))
        self.entries: list[str] = []
        self.on_changed = None
        self._setting = False
        try:
            self._clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            self._clipboard.connect("owner-change", self._on_owner_change)
        except Exception:
            log.debug("clipboard unavailable", exc_info=True)
            self._clipboard = None

    def _on_owner_change(self, *_args) -> None:
        if self._setting:
            return
        GLib.idle_add(self._read_clipboard)

    def _read_clipboard(self) -> bool:
        if self._clipboard is None:
            return False
        try:
            if not self._clipboard.wait_is_text_available():
                return False
            text = self._clipboard.wait_for_text()
        except Exception:
            log.debug("clipboard read failed", exc_info=True)
            return False
        if text:
            self.record(text)
        return False

    def record(self, text: str) -> None:
        if not text or not text.strip():
            return
        if text in self.entries:
            self.entries.remove(text)
        self.entries.insert(0, text)
        del self.entries[self.max_entries :]
        self._notify()

    def set_text(self, text: str) -> None:
        if self._clipboard is None:
            return
        self._setting = True
        try:
            self._clipboard.set_text(text, -1)
            self.record(text)
        except Exception:
            log.exception("could not set clipboard text")
        finally:
            self._setting = False

    def clear(self) -> None:
        self.entries.clear()
        self._notify()

    def _notify(self) -> None:
        if self.on_changed is not None:
            try:
                self.on_changed()
            except Exception:
                log.exception("clipboard listener failed")


class ClipboardPopup(Gtk.Window):
    def __init__(self, history: ClipboardHistory) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.history = history
        self.set_name("clipboard-popup")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_margin_top(12)
        outer.set_margin_bottom(12)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="MOTH // CLIPBOARD")
        title.get_style_context().add_class("launcher-brand")
        title.set_xalign(0.0)
        clear = Gtk.Button(label="Clear")
        clear.set_relief(Gtk.ReliefStyle.NONE)
        clear.set_can_focus(False)
        clear.get_style_context().add_class("clipboard-clear")
        clear.connect("clicked", lambda *_a: self.history.clear())
        header.pack_start(title, True, True, 0)
        header.pack_end(clear, False, False, 0)
        outer.pack_start(header, False, False, 0)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.set_activate_on_single_click(False)
        self.listbox.get_style_context().add_class("clipboard-list")
        self.listbox.connect("row-activated", self._on_row_activated)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(420, 300)
        scroller.add(self.listbox)
        outer.pack_start(scroller, True, True, 0)

        self.empty = Gtk.Label(label="Clipboard history is empty")
        self.empty.get_style_context().add_class("launcher-empty")
        outer.pack_start(self.empty, False, False, 0)

        hint = Gtk.Label(label="Enter copies the selected entry · Esc closes")
        hint.get_style_context().add_class("launcher-hint")
        hint.set_xalign(0.0)
        outer.pack_start(hint, False, False, 0)

        self.add(outer)
        self.connect("key-press-event", self._on_key)
        self.connect("delete-event", lambda *_a: self.hide() or True)
        self.history.on_changed = self._refresh
        self._refresh()

    @property
    def is_open(self) -> bool:
        return self.get_visible()

    def toggle(self) -> None:
        if self.is_open:
            self.hide()
        else:
            self.open()

    def open(self) -> None:
        self._refresh()
        screen = self.get_screen()
        width = min(444, max(300, screen.get_width() - 80))
        _, natural = self.get_preferred_size()
        self.set_default_size(width, min(440, max(260, natural.height)))
        geo = screen.get_monitor_geometry(0)
        self.move(
            geo.x + (geo.width - width) // 2,
            geo.y + 80,
        )
        self.show_all()
        self.present()
        self.listbox.grab_focus()
        row = self.listbox.get_row_at_index(0)
        if row is not None:
            self.listbox.select_row(row)

    def _refresh(self) -> None:
        for row in self.listbox.get_children():
            self.listbox.remove(row)
        for text in self.history.entries:
            row = Gtk.ListBoxRow()
            row.clipboard_text = text  # type: ignore[attr-defined]
            preview = " ".join(text.split())
            if len(preview) > 120:
                preview = preview[:117] + "…"
            label = Gtk.Label(label=preview)
            label.set_xalign(0.0)
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_max_width_chars(52)
            label.get_style_context().add_class("clipboard-item")
            row.add(label)
            self.listbox.add(row)
        self.listbox.show_all()
        self.empty.set_visible(not self.history.entries)

    def _on_row_activated(self, _listbox, row) -> None:
        text = getattr(row, "clipboard_text", "")
        if text:
            self.history.set_text(text)
        self.hide()

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            row = self.listbox.get_selected_row()
            if row is None:
                row = self.listbox.get_row_at_index(0)
            if row is not None:
                self._on_row_activated(self.listbox, row)
            return True
        return False
