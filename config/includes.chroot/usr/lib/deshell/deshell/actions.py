"""Desktop actions shared by the desktop menu, global hotkeys and power menu.

Everything that changes the session lives here so the UI pieces stay thin:
opening applications, taking a screenshot, toggling "show desktop",
adjusting volume and brightness (with an OSD), locking and the logind power
actions with their confirmation dialogs.
"""

from __future__ import annotations

import datetime
import logging
import subprocess
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .logind import PowerManager  # noqa: E402

log = logging.getLogger(__name__)

XTERM = "xterm"
XTERM_ARGS = ["-ls", "-fa", "Monospace", "-fs", "11"]
PCManFM = "pcmanfm"
MOTH_SETTINGS = "moth-settings"


def spawn(argv: list[str], cwd: str | None = None) -> bool:
    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            cwd=cwd,
        )
        return True
    except OSError:
        log.warning("could not launch %s", argv[0])
        return False


def confirm(
    parent: Gtk.Window | None, title: str, secondary: str, ok_label: str
) -> bool:
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.NONE,
        text=title,
    )
    dialog.format_secondary_text(secondary)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button(ok_label, Gtk.ResponseType.OK)
    response = dialog.run()
    dialog.destroy()
    return response == Gtk.ResponseType.OK


class DesktopActions:
    def __init__(self, cfg, parent=None) -> None:
        self.cfg = cfg
        # Optional Gtk.Window (or callable returning one) for dialog parents.
        # The desktop window is DESKTOP type, so dialogs use no parent by
        # default and let the window manager place them normally.
        self.parent = parent
        self.power = PowerManager()
        self.osd = None  # set by the shell
        self.on_lock = None
        self.on_launcher = None
        self._brightness = 1.0

    # -- applications --------------------------------------------------

    def open_terminal(self, cwd: str | None = None) -> None:
        spawn([XTERM, *XTERM_ARGS], cwd=cwd)

    def open_files(self, path: str | None = None) -> None:
        argv = [PCManFM]
        if path:
            argv.append(str(path))
        if not spawn(argv):
            self.open_uri("file://" + str(path or Path.home()))

    def open_settings(self, page: str | None = None) -> None:
        argv = [MOTH_SETTINGS]
        if page:
            argv.append(page)
        spawn(argv)

    def open_uri(self, uri: str) -> bool:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
            return True
        except Exception:
            log.exception("could not open %s", uri)
            return False

    def open_launcher(self) -> None:
        if self.on_launcher is not None:
            self.on_launcher()

    # -- session and power ---------------------------------------------

    def lock(self) -> None:
        if self.on_lock is not None:
            self.on_lock()

    def _parent_window(self):
        return self.parent() if callable(self.parent) else self.parent

    def _confirm_power(self, title: str, secondary: str, ok_label: str, action) -> None:
        if self.power.sandbox:
            secondary += "\n\nSandbox mode: the action is logged, not executed."
        if confirm(self._parent_window(), title, secondary, ok_label):
            action()

    def log_out(self) -> None:
        self._confirm_power(
            "Log out?", "This will end your session.", "Log Out", self.power.log_out
        )

    def restart(self) -> None:
        self._confirm_power(
            "Restart?", "The system will reboot.", "Restart", self.power.reboot
        )

    def shut_down(self) -> None:
        self._confirm_power(
            "Shut down?",
            "The system will power off.",
            "Shut Down",
            self.power.power_off,
        )

    def suspend(self) -> None:
        self._confirm_power(
            "Suspend?",
            "The system will suspend to memory.",
            "Suspend",
            self.power.suspend,
        )

    # -- show desktop --------------------------------------------------

    def toggle_show_desktop(self) -> None:
        try:
            gi.require_version("Wnck", "3.0")
            from gi.repository import Wnck

            screen = Wnck.Screen.get_default()
            if screen is None:
                return
            workspace = screen.get_active_workspace()
            windows = [
                window
                for window in screen.get_windows()
                if window.get_window_type() == Wnck.WindowType.NORMAL
                and not window.is_skip_tasklist()
                and (workspace is None or window.is_on_workspace(workspace))
            ]
            if not windows:
                return
            any_visible = any(not window.is_minimized() for window in windows)
            for window in windows:
                if any_visible:
                    window.minimize()
                else:
                    window.unminimize()
        except Exception:
            log.exception("show desktop failed")

    # -- screenshot ----------------------------------------------------

    def screenshot(self) -> str | None:
        try:
            root = Gdk.get_default_root_window()
            width, height = root.get_width(), root.get_height()
            pixbuf = Gdk.pixbuf_get_from_window(root, 0, 0, width, height)
            if pixbuf is None:
                raise RuntimeError("could not capture the screen")
            pictures = (
                GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
                or str(Path.home())
            )
            directory = Path(pictures)
            directory.mkdir(parents=True, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
            target = directory / f"Screenshot from {stamp}.png"
            counter = 1
            while target.exists():
                target = directory / f"Screenshot from {stamp}-{counter}.png"
                counter += 1
            pixbuf.savev(str(target), "png", [], [])
            log.info("screenshot saved to %s", target)
            if self.osd is not None:
                self.osd.show_text("camera-photo-symbolic", f"Saved {target.name}")
            return str(target)
        except Exception:
            log.exception("screenshot failed")
            if self.osd is not None:
                self.osd.show_text("dialog-error-symbolic", "Screenshot failed")
            return None

    # -- volume and brightness -----------------------------------------

    @staticmethod
    def _volume_module():
        from .panel.modules import volume as volume_mod

        return volume_mod

    def volume_step(self, delta: int) -> None:
        volume_mod = self._volume_module()
        state = volume_mod.read_volume()
        if state is None:
            return
        percent, muted = state
        if muted and delta > 0:
            volume_mod.toggle_mute()
            muted = False
        new = max(0, min(100, percent + delta))
        volume_mod.set_volume(new)
        if self.osd is not None:
            self.osd.show_volume(new, muted)

    def toggle_mute(self) -> None:
        volume_mod = self._volume_module()
        volume_mod.toggle_mute()
        state = volume_mod.read_volume()
        if state is not None and self.osd is not None:
            self.osd.show_volume(state[0], state[1])

    @staticmethod
    def _outputs() -> list[str]:
        try:
            result = subprocess.run(
                ["xrandr", "--query"], capture_output=True, text=True, timeout=3
            )
        except Exception:
            return []
        names: list[str] = []
        for line in result.stdout.splitlines():
            if " connected" in line and "disconnected" not in line:
                names.append(line.split()[0])
        return names

    def _apply_brightness(self, value: float) -> None:
        self._brightness = max(0.25, min(1.0, value))
        for name in self._outputs():
            try:
                subprocess.run(
                    [
                        "xrandr",
                        "--output",
                        name,
                        "--brightness",
                        f"{self._brightness:.2f}",
                    ],
                    capture_output=True,
                    timeout=3,
                )
            except Exception:
                log.debug("xrandr brightness on %s failed", name, exc_info=True)

    def brightness_step(self, delta: float) -> None:
        self._apply_brightness(round(self._brightness + delta, 2))
        if self.osd is not None:
            self.osd.show_brightness(int(round(self._brightness * 100)))
