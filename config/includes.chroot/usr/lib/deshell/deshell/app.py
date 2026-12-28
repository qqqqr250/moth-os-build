"""Application wiring: display, theme, X11 connection and desktop surfaces.

The shell owns everything that makes the session a desktop environment:
panel, launcher, notification daemon and centre, desktop icons, lock screen,
OSD, XSETTINGS theme publishing, idle/suspend locking, DPMS, global hotkeys,
window tiling/overview, clipboard history, screenshots and XDG autostart.
Each piece lives in its own module; this file only constructs them and
connects the callbacks.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import __version__, autostart, theme  # noqa: E402
from .actions import DesktopActions  # noqa: E402
from .clipboard import ClipboardHistory, ClipboardPopup  # noqa: E402
from .config import ShellConfig  # noqa: E402
from .desktop import Desktop  # noqa: E402
from .dnd import is_dnd  # noqa: E402
from .hotkeys import HotkeyManager  # noqa: E402
from .launcher import Launcher  # noqa: E402
from .lock import LockScreen  # noqa: E402
from .notification_ui import NotificationStack  # noqa: E402
from .notifications import NotificationServer  # noqa: E402
from .notify_center import NotificationCenter  # noqa: E402
from .osd import Osd  # noqa: E402
from .panel.panel import Panel  # noqa: E402
from .screenshot import ScreenshotTool  # noqa: E402
from .screensaver import (  # noqa: E402
    DpmsManager,
    IdleMonitor,
    LogindWatcher,
    ScreenSaverService,
)
from .session import SingleInstance, install_signal_handlers  # noqa: E402
from .windowops import WindowOps, WorkspaceOverview  # noqa: E402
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
        self.notification_center = None
        self.lock_screen = None
        self.osd = None
        self.actions = None
        self.hotkeys = None
        self.screensaver = None
        self.idle = None
        self.logind = None
        self.dpms = None
        self.screenshot_tool = None
        self.clipboard_history = None
        self.clipboard_popup = None
        self.overview = None
        self.window_ops = None
        self._panel_top = 0
        self._panel_bottom = 0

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
            self._panel_top = panel_top
            self._panel_bottom = panel_bottom

            self.osd = Osd(bottom_offset=panel_bottom)
            self.screenshot_tool = ScreenshotTool(
                on_done=self._on_screenshot_done, copy=cfg.screenshot.copy_to_clipboard
            )
            self.clipboard_history = ClipboardHistory()
            self.clipboard_popup = ClipboardPopup(self.clipboard_history)
            self.overview = WorkspaceOverview()
            self.window_ops = WindowOps(self.x11, self._work_area)

            self.panel = Panel(cfg.panel, self.x11)
            self.launcher = Launcher(cfg.launcher)
            self.panel.on_launcher = self.launcher.toggle
            self.launcher.on_ram = self.panel.open_memory_popup

            if cfg.notifications.enabled:
                stack = NotificationStack(
                    cfg.notifications.max_visible, panel_bottom
                )
                server = NotificationServer(cfg.notifications.timeout)
                center = NotificationCenter(cfg.notifications.history)
                center.on_close = server.close
                center.on_action = server.invoke_action
                server.on_notify = self._on_notify
                server.on_close = stack.remove
                stack.on_dismiss = server.close
                stack.on_action = self._on_toast_action
                server.start()
                self.notification_stack = stack
                self.notification_server = server
                self.notification_center = center
                self.panel.notification_center = center
                for widget in self.panel._modules:
                    if (
                        getattr(widget, "module_name", "") == "notify"
                        and hasattr(widget, "refresh")
                    ):
                        center.add_listener(widget.refresh)

            self.lock_screen = LockScreen(cfg.lock, on_unlock=self._on_unlocked)
            self.panel.on_lock = self.lock

            self.actions = DesktopActions(cfg)
            self.actions.osd = self.osd
            self.actions.screenshot_tool = self.screenshot_tool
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
            self.idle.start()
            if cfg.lock.enabled:
                self.logind.start()
            self.dpms = DpmsManager(self.idle, cfg.power.dpms_minutes * 60)
            self.dpms.start()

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
        ops = self.window_ops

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
            ("screenshot", hk.screenshot, unlocked(lambda: actions.screenshot())),
            (
                "screenshot_region",
                hk.screenshot_region,
                unlocked(lambda: actions.screenshot(region=True)),
            ),
            (
                "screenshot_delay",
                hk.screenshot_delay,
                unlocked(
                    lambda: actions.screenshot(
                        delay=self.cfg.screenshot.delay_seconds
                    )
                ),
            ),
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
            ("overview", hk.overview, unlocked(self.overview.toggle)),
            ("clipboard", hk.clipboard, unlocked(self.clipboard_popup.toggle)),
            ("tile_left", hk.tile_left, unlocked(lambda: ops.tile("left"))),
            ("tile_right", hk.tile_right, unlocked(lambda: ops.tile("right"))),
            ("tile_maximize", hk.tile_maximize, unlocked(ops.maximize)),
            ("tile_minimize", hk.tile_minimize, unlocked(ops.minimize)),
            (
                "workspace_left",
                hk.workspace_left,
                unlocked(lambda: ops.move_workspace(-1)),
            ),
            (
                "workspace_right",
                hk.workspace_right,
                unlocked(lambda: ops.move_workspace(1)),
            ),
        ]
        return [
            (name, accelerator, callback)
            for name, accelerator, callback in bindings
            if accelerator
        ]

    # -- notifications -------------------------------------------------

    def _on_notify(self, notification) -> None:
        center = self.notification_center
        if center is not None:
            center.add(notification)
        if (
            self.notification_stack is not None
            and not self._is_locked()
            and not is_dnd()
        ):
            self.notification_stack.show(notification)

    def _on_toast_action(self, nid: int, key: str) -> None:
        if self.notification_server is not None:
            self.notification_server.invoke_action(nid, key)
        if self.notification_center is not None:
            self.notification_center.remove(nid)

    # -- session -------------------------------------------------------

    def _is_locked(self) -> bool:
        return self.lock_screen is not None and self.lock_screen.is_active

    def _work_area(self) -> tuple[int, int, int, int]:
        geo = self.screen.get_monitor_geometry(0)
        top = self._panel_top
        bottom = self._panel_bottom
        return (
            geo.x,
            geo.y + top,
            geo.width,
            max(1, geo.height - top - bottom),
        )

    def _on_screenshot_done(self, path) -> None:
        if path and self.osd is not None:
            self.osd.show_text("camera-photo-symbolic", f"Saved {Path(path).name}")

    def lock(self) -> None:
        """Lock the session now (hotkey, power menu, ScreenSaver.Lock)."""
        if self.lock_screen is None or self.lock_screen.is_active:
            return
        try:
            if self.launcher is not None and self.launcher.get_visible():
                self.launcher.hide()
            if self.overview is not None and self.overview.is_open:
                self.overview.close_overview()
            if self.clipboard_popup is not None and self.clipboard_popup.is_open:
                self.clipboard_popup.hide()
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
        for obj in (self.dpms, self.idle, self.logind, self.screensaver):
            stop = getattr(obj, "stop", None)
            if stop is not None:
                try:
                    stop()
                except Exception:
                    log.exception("session service stop failed")
        self.dpms = None
        self.idle = None
        self.logind = None
        self.screensaver = None
        if self.lock_screen is not None and self.lock_screen.is_active:
            try:
                self.lock_screen._unlock()
            except Exception:
                pass
        if self.overview is not None:
            try:
                self.overview.destroy()
            except Exception:
                pass
            self.overview = None
        if self.clipboard_popup is not None:
            try:
                self.clipboard_popup.destroy()
            except Exception:
                pass
            self.clipboard_popup = None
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
