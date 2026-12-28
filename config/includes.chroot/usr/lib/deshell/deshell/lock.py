"""Lock screen: a fullscreen password prompt authenticated through PAM.

One fullscreen window is created per monitor so every display is covered.
The primary monitor's window takes an active keyboard/pointer grab, which
also stops the window manager's global shortcuts (workspace switching,
launcher, ...) from firing while the screen is locked. Authentication runs
in a worker thread so the clock keeps ticking while PAM thinks.
"""

from __future__ import annotations

import datetime
import getpass
import locale
import logging
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import pam  # noqa: E402
from .config import LockConfig  # noqa: E402

log = logging.getLogger(__name__)


class LockScreen:
    def __init__(self, cfg: LockConfig, on_unlock=None) -> None:
        self.cfg = cfg
        self.on_unlock = on_unlock
        self._windows: list[Gtk.Window] = []
        self._entries: list[Gtk.Entry] = []
        self._buttons: list[Gtk.Button] = []
        self._errors: list[Gtk.Label] = []
        self._clocks: list[Gtk.Label] = []
        self._dates: list[Gtk.Label] = []
        self._tick_id: int | None = None
        self._grab_win: Gtk.Window | None = None
        self._grabbed = False
        self._active = False
        self._busy = False
        self._username = getpass.getuser()

    @property
    def is_active(self) -> bool:
        return self._active

    # -- lifecycle -----------------------------------------------------

    def lock(self) -> bool:
        if self._active:
            return True
        try:
            locale.setlocale(locale.LC_TIME, "")
        except locale.Error:
            pass
        self._active = True
        self._build()
        self._show()
        self._tick()
        self._tick_id = GLib.timeout_add_seconds(1, self._tick)
        GLib.timeout_add(120, self._grab)
        GLib.timeout_add_seconds(2, self._ensure_grab)
        log.info("screen locked")
        return True

    def _unlock(self) -> None:
        if not self._active:
            return
        self._active = False
        self._ungrab()
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        for window in self._windows:
            try:
                window.destroy()
            except Exception:
                pass
        self._windows.clear()
        self._entries.clear()
        self._buttons.clear()
        self._errors.clear()
        self._clocks.clear()
        self._dates.clear()
        self._grab_win = None
        log.info("screen unlocked")
        if self.on_unlock is not None:
            try:
                self.on_unlock()
            except Exception:
                log.exception("unlock callback failed")

    # -- construction --------------------------------------------------

    def _build(self) -> None:
        screen = Gdk.Screen.get_default()
        if screen is None:
            raise RuntimeError("cannot open display")
        monitors = screen.get_n_monitors()
        if monitors <= 0:
            monitors = 1
        for index in range(monitors):
            window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
            window.set_name("lockscreen")
            window.set_title("MOTH OS Lock Screen")
            window.set_decorated(False)
            window.set_resizable(False)
            window.set_skip_taskbar_hint(True)
            window.set_skip_pager_hint(True)
            window.set_keep_above(True)
            window.set_accept_focus(True)
            window.set_focus_on_map(True)
            visual = screen.get_rgba_visual()
            if visual is not None:
                window.set_visual(visual)
            window.get_style_context().add_class("lock-surface")

            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            outer.set_valign(Gtk.Align.CENTER)
            outer.set_halign(Gtk.Align.CENTER)

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            card.get_style_context().add_class("lock-card")
            card.set_size_request(360, -1)

            brand = Gtk.Label(label="MOTH // LOCKED")
            brand.get_style_context().add_class("lock-brand")
            card.pack_start(brand, False, False, 0)

            clock = Gtk.Label(label="")
            clock.get_style_context().add_class("lock-clock")
            date = Gtk.Label(label="")
            date.get_style_context().add_class("lock-date")
            self._clocks.append(clock)
            self._dates.append(date)
            if self.cfg.show_clock:
                card.pack_start(clock, False, False, 0)
                card.pack_start(date, False, False, 0)

            avatar = Gtk.Image.new_from_icon_name(
                "avatar-default-symbolic", Gtk.IconSize.DIALOG
            )
            avatar.set_pixel_size(64)
            avatar.get_style_context().add_class("lock-avatar")
            card.pack_start(avatar, False, False, 6)

            user = Gtk.Label(label=self._username)
            user.get_style_context().add_class("lock-user")
            card.pack_start(user, False, False, 0)

            entry = Gtk.Entry()
            entry.set_visibility(False)
            entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            entry.set_placeholder_text("Password")
            entry.set_alignment(0.5)
            entry.get_style_context().add_class("lock-entry")
            entry.connect("activate", self._on_activate)
            self._entries.append(entry)
            card.pack_start(entry, False, False, 4)

            error = Gtk.Label(label="")
            error.get_style_context().add_class("lock-error")
            error.set_no_show_all(True)
            self._errors.append(error)
            card.pack_start(error, False, False, 0)

            button = Gtk.Button(label="Unlock")
            button.get_style_context().add_class("lock-button")
            button.connect("clicked", self._on_activate)
            self._buttons.append(button)
            card.pack_start(button, False, False, 2)

            hint = Gtk.Label(label="Enter your password to unlock")
            hint.get_style_context().add_class("lock-hint")
            card.pack_start(hint, False, False, 4)

            outer.pack_start(card, False, False, 0)
            window.add(outer)
            window.connect("key-press-event", self._on_key)
            window.connect("map-event", self._on_map, index)
            window.connect("delete-event", self._on_delete)
            self._windows.append(window)

    def _show(self) -> None:
        screen = Gdk.Screen.get_default()
        for index, window in enumerate(self._windows):
            window.show_all()
            try:
                window.fullscreen_on_monitor(screen, index)
            except Exception:
                geo = screen.get_monitor_geometry(index)
                window.set_default_size(max(1, geo.width), max(1, geo.height))
                window.move(geo.x, geo.y)
        if self._windows:
            self._windows[0].present()

    # -- events --------------------------------------------------------

    def _on_map(self, _window, _event, index: int) -> bool:
        if index == 0:
            self._focus_entry()
            GLib.idle_add(self._grab)
        return False

    def _focus_entry(self) -> None:
        if self._entries and self._entries[0].get_sensitive():
            self._entries[0].grab_focus()

    def _on_key(self, _window, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            return True
        return False

    def _on_delete(self, *_args) -> bool:
        return True

    def _on_activate(self, *_args) -> None:
        self._submit()

    def _submit(self) -> None:
        if self._busy or not self._active or not self._entries:
            return
        password = self._entries[0].get_text()
        for entry in self._entries:
            entry.set_text("")
        if not password:
            self._set_error("Enter your password")
            self._focus_entry()
            return
        self._busy = True
        for entry in self._entries:
            entry.set_sensitive(False)
        for button in self._buttons:
            button.set_sensitive(False)
        self._set_error("")
        username = self._username

        def work() -> None:
            try:
                ok = pam.authenticate(username, password)
            except Exception:
                log.exception("PAM authentication crashed")
                ok = False
            GLib.idle_add(self._done, ok)

        threading.Thread(target=work, name="deshell-pam", daemon=True).start()

    def _done(self, ok: bool) -> bool:
        self._busy = False
        if not self._active:
            return False
        if ok:
            self._unlock()
            return False
        for entry in self._entries:
            entry.set_sensitive(True)
        for button in self._buttons:
            button.set_sensitive(True)
        self._set_error("Incorrect password. Try again.")
        self._focus_entry()
        return False

    def _set_error(self, text: str) -> None:
        for label in self._errors:
            label.set_text(text)
            label.set_visible(bool(text))

    # -- grabbing ------------------------------------------------------

    def _grab(self) -> bool:
        if not self._active or self._grabbed or not self._windows:
            return False
        window = self._windows[0]
        gdk_window = window.get_window()
        if gdk_window is None:
            GLib.timeout_add(100, self._grab)
            return False
        seat = Gdk.Display.get_default().get_default_seat()
        status = seat.grab(
            gdk_window, Gdk.SeatCapabilities.ALL, True, None, None, None
        )
        if status == Gdk.GrabStatus.SUCCESS:
            self._grabbed = True
            self._grab_win = window
            window.grab_add()
            window.present()
            self._focus_entry()
            log.debug("lock screen grabbed keyboard and pointer")
        else:
            log.warning("could not grab input for the lock screen (%s)", status)
        return False

    def _ensure_grab(self) -> bool:
        if not self._active:
            return False
        if not self._grabbed:
            self._grab()
        return True

    def _ungrab(self) -> None:
        if self._grabbed and self._grab_win is not None:
            try:
                self._grab_win.grab_remove()
            except Exception:
                pass
            try:
                seat = Gdk.Display.get_default().get_default_seat()
                seat.ungrab()
            except Exception:
                pass
        self._grabbed = False
        self._grab_win = None

    # -- clock ---------------------------------------------------------

    def _tick(self) -> bool:
        now = datetime.datetime.now()
        clock_text = now.strftime("%H:%M")
        date_text = now.strftime("%A, %d %B %Y")
        for label in self._clocks:
            label.set_text(clock_text)
        for label in self._dates:
            label.set_text(date_text)
        return True
