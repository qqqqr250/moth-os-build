"""Application wiring: display, theme, X11 connection and desktop surfaces.

The shell owns everything that makes the session a desktop environment:
panel, launcher, notification daemon, desktop icons, lock screen, OSD,
XSETTINGS theme publishing, idle/suspend locking, global hotkeys and XDG
autostart. Each piece lives in its own module; this file only constructs them
and connects the callbacks.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import __version__, autostart, theme  # noqa: E402
from .actions import DesktopActions  # noqa: E402
from .config import ShellConfig  # noqa: E402
from .desktop import Desktop  # noqa: E402
from .hotkeys import HotkeyManager  # noqa: E402
from .launcher import Launcher  # noqa: E402
from .lock import LockScreen  # noqa: E402
from .notification_ui import NotificationStack  # noqa: E402
from .notifications import NotificationServer  # noqa: E402
from .osd import Osd  # noqa: E402
from .panel.panel import Panel  # noqa: E402
from .screensaver import IdleMonitor, LogindWatcher, ScreenSaverService  # noqa: E402
from .session import SingleInstance, install_signal_handlers  # noqa: E402
from .x11 import X11  # noqa: E402
from .xsettings import XSettingsManager  # noqa: E402

log = logging.getLogger(__name__)

# XDG autostart entries the session already starts itself: xinitrc launches
# the PolicyKit agent for the deshell session before deshell runs.
AUTOSTART_SKIP = ("lxpolkit.desktop",)


class Shell:
    def __init__(self, cfg: ShellConfig) -> None:
        self.cfg = cfg
        Gtk.init(None)

        self._lock = SingleInstance()
        if not self._lock.acquire():
            raise RuntimeError("another deshell instance is already running")

        self.x11 = None
        self.xsettings = None
        self.desktop = None
        self.panel = None
        self.launcher = None
        self.notification_stack = None
        self.notification_server = None
        self.lock_screen = None
        self.osd = None
        self.actions = None
        self.hotkeys = None
        self.screensaver = None
        self.idle = None
        self.logind = None

        try:
            self.screen = Gdk.Screen.get_default()
            if self.screen is None:
                raise RuntimeError("cannot open display")

            settings = Gtk.Settings.get_default()
            if settings is not None:
                try:
                    settings.set_property(
                        "gtk-application-prefer-dark-theme",
                        bool(cfg.theme.prefer_dark),
                    )
                    settings.set_property("gtk-icon-theme-name", cfg.theme.icon_theme)
                except Exception:
                    log.debug("could not set Gtk.Settings", exc_info=True)

            theme.install(self.screen, cfg.theme)
            self.x11 = X11()

            # Publish the theme to every GTK application through XSETTINGS.
            try:
                self.xsettings = XSettingsManager()
                self.xsettings.apply(cfg.theme)
            except Exception:
                log.exception("XSETTINGS manager failed to start")
                self.xsettings = None

            panel_bottom = (
                cfg.panel.height + cfg.panel.margin
                if cfg.panel.position == "bottom"
                else 0
            )
            panel_top = (
                cfg.panel.height + cfg.panel.margin
                if cfg.panel.position == "top"
                else 0
            )
            self.osd = Osd(bottom_offset=panel_bottom)

            self.panel = Panel(cfg.panel, self.x11)
            self.launcher = Launcher(cfg.launcher)
            self.panel.on_launcher = self.launcher.toggle
            self.launcher.on_ram = self.panel.open_memory_popup

            if cfg.notifications.enabled:
                stack = NotificationStack(
                    cfg.notifications.max_visible, panel_bottom
                )
                server = NotificationServer(cfg.notifications.timeout)
                server.on_notify = stack.show
                server.on_close = stack.remove
                stack.on_dismiss = server.close
                stack.on_action = server.invoke_action
                server.start()
                self.notification_stack = stack
                self.notification_server = server

            self.lock_screen = LockScreen(cfg.lock, on_unlock=self._on_unlocked)
            self.panel.on_lock = self.lock

            self.actions = DesktopActions(cfg)
            self.actions.osd = self.osd
            self.actions.on_lock = self.lock
            self.actions.on_launcher = self.launcher.toggle

            self.desktop = Desktop(
                cfg.desktop,
                cfg.theme,
                self.actions,
                top_offset=panel_top,
                bottom_offset=panel_bottom,
            )

            self.screensaver = ScreenSaverService(
                self.lock, lambda: self.lock_screen.is_active
            )
            self.screensaver.start()

            self.idle = IdleMonitor(
                cfg.lock.idle_minutes * 60,
                self.lock_if_idle,
                lambda: self.screensaver.inhibited,
            )
            self.logind = LogindWatcher(self.lock)
            if cfg.lock.enabled:
                self.idle.start()
                self.logind.start()

            self.hotkeys = HotkeyManager(self._hotkey_bindings())
            self.hotkeys.start()

            self._export_session_environment()
            if cfg.session.autostart:
                GLib.idle_add(self._launch_autostart)

            install_signal_handlers(self.quit)
        except Exception:
            self._cleanup()
            self._lock.release()
            raise

        display = Gdk.Display.get_default()
        name = display.get_name() if display is not None else "?"
        log.info("deshell %s on display %s", __version__, name)

    # -- hotkeys -------------------------------------------------------

    def _hotkey_bindings(self) -> list[tuple[str, str, object]]:
        hk = self.cfg.hotkeys
        actions = self.actions

        def unlocked(callback):
            """Ignore session shortcuts while the lock screen is up."""

            def run():
                if self.lock_screen is not None and self.lock_screen.is_active:
                    return
                callback()

            return run

        bindings = [
            ("launcher", self.cfg.launcher.hotkey, unlocked(self.launcher.toggle)),
            ("lock", hk.lock, self.lock),
            ("terminal", hk.terminal, unlocked(actions.open_terminal)),
            ("files", hk.files, unlocked(actions.open_files)),
            (
                "show_desktop",
                hk.show_desktop,
                unlocked(actions.toggle_show_desktop),
            ),
            ("screenshot", hk.screenshot, unlocked(actions.screenshot)),
            ("volume_up", hk.volume_up, unlocked(lambda: actions.volume_step(5))),
            (
                "volume_down",
                hk.volume_down,
                unlocked(lambda: actions.volume_step(-5)),
            ),
            ("mute", hk.mute, unlocked(actions.toggle_mute)),
            (
                "brightness_up",
                hk.brightness_up,
                unlocked(lambda: actions.brightness_step(0.1)),
            ),
            (
                "brightness_down",
                hk.brightness_down,
                unlocked(lambda: actions.brightness_step(-0.1)),
            ),
        ]
        return [
            (name, accelerator, callback)
            for name, accelerator, callback in bindings
            if accelerator
        ]

    # -- session -------------------------------------------------------

    def lock(self) -> None:
        """Lock the session now (hotkey, power menu, ScreenSaver.Lock)."""
        if self.lock_screen is None or self.lock_screen.is_active:
            return
        try:
            if self.launcher is not None and self.launcher.get_visible():
                self.launcher.hide()
            if self.notification_stack is not None:
                self.notification_stack.set_suppressed(True)
            self.lock_screen.lock()
        except Exception:
            log.exception("could not lock the screen")
            if self.notification_stack is not None:
                self.notification_stack.set_suppressed(False)

    def lock_if_idle(self) -> None:
        if (
            self.cfg.lock.enabled
            and self.lock_screen is not None
            and not self.lock_screen.is_active
        ):
            self.lock()

    def _on_unlocked(self) -> None:
        if self.notification_stack is not None:
            self.notification_stack.set_suppressed(False)

    def _export_session_environment(self) -> None:
        os.environ["XDG_CURRENT_DESKTOP"] = "deshell"
        os.environ["XDG_SESSION_DESKTOP"] = "deshell"
        os.environ["DESKTOP_SESSION"] = "deshell"
        helper = shutil.which("dbus-update-activation-environment")
        if helper is None:
            return
        try:
            subprocess.run(
                [
                    helper,
                    "--systemd",
                    "XDG_CURRENT_DESKTOP",
                    "XDG_SESSION_DESKTOP",
                    "DESKTOP_SESSION",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
        except Exception:
            log.debug("dbus-update-activation-environment failed", exc_info=True)

    def _launch_autostart(self) -> bool:
        try:
            entries = autostart.iter_entries(skip=AUTOSTART_SKIP)
        except Exception:
            log.exception("autostart scan failed")
            return False
        env = dict(os.environ)
        env["XDG_CURRENT_DESKTOP"] = "deshell"
        env["XDG_SESSION_DESKTOP"] = "deshell"
        env["DESKTOP_SESSION"] = "deshell"
        immediate = [entry for entry in entries if entry.delay <= 0]
        delayed = [entry for entry in entries if entry.delay > 0]
        if immediate:
            started = autostart.launch_entries(immediate, env)
            log.info("autostart: started %s", ", ".join(started) or "nothing")
        for entry in delayed:
            GLib.timeout_add_seconds(entry.delay, self._launch_delayed, entry, env)
        return False

    def _launch_delayed(self, entry, env) -> bool:
        autostart.launch_entries([entry], env)
        return False

    # -- lifecycle -----------------------------------------------------

    def run(self) -> None:
        # The desktop goes first so the panel is stacked above it even before
        # the window manager has applied the DESKTOP hint.
        self.desktop.show_all()
        self.panel.show_all()
        try:
            Gtk.main()
        finally:
            self._cleanup()
            self._lock.release()

    def _cleanup(self) -> None:
        for obj in (self.idle, self.logind, self.screensaver):
            stop = getattr(obj, "stop", None)
            if stop is not None:
                try:
                    stop()
                except Exception:
                    log.exception("session service stop failed")
        self.idle = None
        self.logind = None
        self.screensaver = None
        if self.lock_screen is not None and self.lock_screen.is_active:
            try:
                self.lock_screen._unlock()
            except Exception:
                pass
        if self.desktop is not None:
            try:
                self.desktop.shutdown()
            except Exception:
                log.exception("desktop shutdown failed")
        if self.panel is not None:
            try:
                self.panel.shutdown()
            except Exception:
                log.exception("panel shutdown failed")
        if self.notification_server is not None:
            try:
                self.notification_server.stop()
            except Exception:
                log.exception("notification server stop failed")
            self.notification_server = None
        if self.xsettings is not None:
            try:
                self.xsettings.close()
            except Exception:
                log.exception("xsettings close failed")
            self.xsettings = None
        if self.x11 is not None:
            try:
                self.x11.close()
            except Exception:
                pass
            self.x11 = None

    def quit(self) -> None:
        Gtk.main_quit()
