"""Session screen saver: D-Bus service, idle detection and logind hooks.

* :class:`ScreenSaverService` owns ``org.freedesktop.ScreenSaver`` on the
  session bus so applications can inhibit idle locking, ask for the lock
  state and trigger a lock (``deshell --lock`` and ``loginctl lock-session``
  users go through here).
* :class:`IdleMonitor` asks the XScreenSaver extension how long the user has
  been idle and calls back once the configured limit is reached.
* :class:`LogindWatcher` listens for logind's session ``Lock`` signal and for
  ``PrepareForSleep`` so the screen locks before the machine suspends.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import subprocess

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

log = logging.getLogger(__name__)

SS_BUS_NAME = "org.freedesktop.ScreenSaver"
SS_PATH = "/org/freedesktop/ScreenSaver"
SS_LEGACY_PATH = "/ScreenSaver"

SS_XML = """\
<node>
  <interface name="org.freedesktop.ScreenSaver">
    <method name="Lock"/>
    <method name="GetActive">
      <arg name="value" type="b" direction="out"/>
    </method>
    <method name="Inhibit">
      <arg name="application_name" type="s" direction="in"/>
      <arg name="reason" type="s" direction="in"/>
      <arg name="cookie" type="u" direction="out"/>
    </method>
    <method name="UnInhibit">
      <arg name="cookie" type="u" direction="in"/>
    </method>
    <method name="SimulateUserActivity"/>
    <signal name="ActiveChanged">
      <arg name="new_value" type="b"/>
    </signal>
  </interface>
</node>
"""


class ScreenSaverService:
    """Owns ``org.freedesktop.ScreenSaver`` on the session bus."""

    def __init__(self, on_lock, is_active) -> None:
        self.on_lock = on_lock
        self.is_active = is_active
        self._conn = None
        self._node = Gio.DBusNodeInfo.new_for_xml(SS_XML)
        self._inhibitors: dict[int, tuple[str, str]] = {}
        self._next_cookie = 1
        self._owner_id = 0
        self._owner_subs: dict[str, int] = {}

    def start(self) -> None:
        self._owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            SS_BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            self._on_acquired,
            None,
            self._on_lost,
        )

    def stop(self) -> None:
        if self._conn is not None:
            for sub in self._owner_subs.values():
                try:
                    self._conn.signal_unsubscribe(sub)
                except Exception:
                    pass
        self._owner_subs.clear()
        if self._owner_id:
            try:
                Gio.bus_unown_name(self._owner_id)
            except Exception:
                pass
            self._owner_id = 0
        self._conn = None

    def _on_acquired(self, connection, name: str) -> None:
        self._conn = connection
        for path in (SS_PATH, SS_LEGACY_PATH):
            try:
                connection.register_object(
                    path,
                    self._node.interfaces[0],
                    self._on_call,
                    None,
                    None,
                )
            except Exception:
                log.exception("screensaver: cannot register %s", path)
        log.info("screensaver: owning %s", name)

    def _on_lost(self, _connection, name: str) -> None:
        self._conn = None
        log.warning("screensaver: lost %s", name)

    @property
    def inhibited(self) -> bool:
        return bool(self._inhibitors)

    def _on_owner_changed(self, _conn, _sender, _path, _iface, _signal, params) -> None:
        try:
            name, _old, new = params.unpack()
        except Exception:
            return
        if new:
            return
        stale = [c for c, (owner, _reason) in self._inhibitors.items() if owner == name]
        for cookie in stale:
            self._inhibitors.pop(cookie, None)
        if stale:
            log.info(
                "screensaver: released %d inhibitor(s) of vanished client %s",
                len(stale),
                name,
            )
        sub = self._owner_subs.pop(name, None)
        if sub is not None and self._conn is not None:
            try:
                self._conn.signal_unsubscribe(sub)
            except Exception:
                pass

    def _on_call(
        self,
        connection,
        sender,
        object_path,
        interface_name,
        method_name,
        parameters,
        invocation,
    ) -> None:
        try:
            if method_name == "Lock":
                self.on_lock()
                invocation.return_value(None)
            elif method_name == "GetActive":
                invocation.return_value(
                    GLib.Variant("(b)", (bool(self.is_active()),))
                )
            elif method_name == "Inhibit":
                app_name, reason = parameters.unpack()
                cookie = self._next_cookie
                self._next_cookie += 1
                sender_name = sender or ""
                self._inhibitors[cookie] = (sender_name, f"{app_name}: {reason}")
                log.info(
                    "screensaver: idle lock inhibited by %s (%s)", app_name, reason
                )
                # Drop the inhibitor if the client disappears without UnInhibit.
                if sender_name and sender_name not in self._owner_subs:
                    try:
                        sub = connection.signal_subscribe(
                            "org.freedesktop.DBus",
                            "org.freedesktop.DBus",
                            "NameOwnerChanged",
                            "/org/freedesktop/DBus",
                            sender_name,
                            Gio.DBusSignalFlags.NONE,
                            self._on_owner_changed,
                            None,
                        )
                        self._owner_subs[sender_name] = sub
                    except Exception:
                        log.debug("screensaver: cannot watch %s", sender_name)
                invocation.return_value(GLib.Variant("(u)", (cookie,)))
            elif method_name == "UnInhibit":
                (cookie,) = parameters.unpack()
                if self._inhibitors.pop(int(cookie), None) is not None:
                    log.info("screensaver: inhibitor %s released", cookie)
                invocation.return_value(None)
            elif method_name == "SimulateUserActivity":
                invocation.return_value(None)
            else:
                invocation.return_dbus_error(
                    "org.freedesktop.DBus.Error.UnknownMethod", method_name
                )
        except Exception as exc:
            log.exception("screensaver: %s failed", method_name)
            try:
                invocation.return_dbus_error(
                    "org.freedesktop.DBus.Error.Failed", str(exc)
                )
            except Exception:
                pass


class _XScreenSaverInfo(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("til_or_since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("eventMask", ctypes.c_ulong),
    ]


class IdleMonitor:
    """Calls ``on_idle`` after ``idle_seconds`` without user input."""

    def __init__(self, idle_seconds: int, on_idle, is_inhibited=None) -> None:
        self.idle_seconds = int(idle_seconds)
        self.on_idle = on_idle
        self.is_inhibited = is_inhibited or (lambda: False)
        self._libx11 = None
        self._libxss = None
        self._display = None
        self._root = 0
        self._info = None
        self._poll_id: int | None = None
        self.available = False

    def ensure(self) -> bool:
        """Load the X connection on first use; returns True when available."""
        if self._display is None and not self.available:
            self._load()
        return self.available

    def start(self) -> None:
        self.ensure()
        if not self.available:
            if self.idle_seconds > 0:
                log.warning(
                    "idle lock unavailable: XScreenSaver extension not found"
                )
            return
        if self.idle_seconds > 0:
            self._poll_id = GLib.timeout_add_seconds(5, self._poll)
            log.info("idle lock after %d seconds", self.idle_seconds)
        else:
            log.info("idle lock disabled (idle_minutes = 0)")

    def _load(self) -> None:
        try:
            libx11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
            libxss = ctypes.CDLL(ctypes.util.find_library("Xss") or "libXss.so.1")
        except OSError as exc:
            log.debug("libXss not available: %s", exc)
            return
        libx11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        libx11.XOpenDisplay.restype = ctypes.c_void_p
        libx11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        libx11.XDefaultRootWindow.restype = ctypes.c_ulong
        libx11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        libxss.XScreenSaverQueryExtension.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
        ]
        libxss.XScreenSaverQueryExtension.restype = ctypes.c_int
        libxss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
        libxss.XScreenSaverQueryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(_XScreenSaverInfo),
        ]
        libxss.XScreenSaverQueryInfo.restype = ctypes.c_int

        display = libx11.XOpenDisplay(None)
        if not display:
            return
        event_base = ctypes.c_int()
        error_base = ctypes.c_int()
        if not libxss.XScreenSaverQueryExtension(
            display, ctypes.byref(event_base), ctypes.byref(error_base)
        ):
            libx11.XCloseDisplay(display)
            return
        info = libxss.XScreenSaverAllocInfo()
        if not info:
            libx11.XCloseDisplay(display)
            return
        self._libx11 = libx11
        self._libxss = libxss
        self._display = display
        self._root = libx11.XDefaultRootWindow(display)
        self._info = info
        self.available = True

    def idle_ms(self) -> int | None:
        if not self.available or self._info is None:
            return None
        if not self._libxss.XScreenSaverQueryInfo(
            self._display, self._root, self._info
        ):
            return None
        return int(self._info.contents.idle)

    def _poll(self) -> bool:
        idle = self.idle_ms()
        if idle is not None and idle >= self.idle_seconds * 1000:
            if not self.is_inhibited():
                try:
                    self.on_idle()
                except Exception:
                    log.exception("idle callback failed")
        return True

    def stop(self) -> None:
        if self._poll_id is not None:
            GLib.source_remove(self._poll_id)
            self._poll_id = None
        if self._display and self._libx11 is not None:
            try:
                self._libx11.XCloseDisplay(self._display)
            except Exception:
                pass
        self._display = None
        self.available = False


class LogindWatcher:
    """Locks the session on logind's Lock signal and before suspend."""

    def __init__(self, on_lock) -> None:
        self.on_lock = on_lock
        self._conn = None
        self._subs: list[int] = []

    def start(self) -> None:
        try:
            self._conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except Exception:
            log.info("logind: system bus unavailable; lock-on-suspend disabled")
            return
        session_path = None
        try:
            reply = self._conn.call_sync(
                "org.freedesktop.login1",
                "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager",
                "GetSession",
                GLib.Variant("(s)", ("auto",)),
                GLib.VariantType.new("(o)"),
                Gio.DBusCallFlags.NONE,
                1500,
                None,
            )
            session_path = reply.unpack()[0]
        except Exception as exc:
            log.debug("logind: GetSession failed: %s", exc)
        try:
            self._subs.append(
                self._conn.signal_subscribe(
                    "org.freedesktop.login1",
                    "org.freedesktop.login1.Session",
                    "Lock",
                    session_path,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    self._on_lock_signal,
                    None,
                )
            )
            self._subs.append(
                self._conn.signal_subscribe(
                    "org.freedesktop.login1",
                    "org.freedesktop.login1.Manager",
                    "PrepareForSleep",
                    "/org/freedesktop/login1",
                    None,
                    Gio.DBusSignalFlags.NONE,
                    self._on_sleep_signal,
                    None,
                )
            )
            log.info("logind: watching session %s", session_path or "(any)")
        except Exception:
            log.exception("logind: cannot subscribe to signals")

    def _on_lock_signal(self, *_args) -> None:
        log.info("logind: Lock signal received")
        GLib.idle_add(self._fire)

    def _on_sleep_signal(self, _conn, _sender, _path, _iface, _signal, params) -> None:
        try:
            sleeping = bool(params.unpack()[0])
        except Exception:
            sleeping = False
        if sleeping:
            log.info("logind: system is about to sleep; locking first")
            GLib.idle_add(self._fire)

    def _fire(self) -> bool:
        try:
            self.on_lock()
        except Exception:
            log.exception("lock callback failed")
        return False

    def stop(self) -> None:
        if self._conn is not None:
            for sub in self._subs:
                try:
                    self._conn.signal_unsubscribe(sub)
                except Exception:
                    pass
        self._subs.clear()
        self._conn = None


class DpmsManager:
    """Blanks the display (DPMS off) after a shorter idle period than the lock.

    Uses the X connection of an :class:`IdleMonitor`; ``xset dpms force off``
    turns the output off and any input wakes it again.
    """

    def __init__(self, idle_monitor: IdleMonitor, seconds: int) -> None:
        self.idle = idle_monitor
        self.seconds = int(seconds)
        self._off = False
        self._poll_id: int | None = None

    def start(self) -> None:
        if self.seconds <= 0:
            return
        if not self.idle.ensure():
            log.info("DPMS blanking unavailable: XScreenSaver extension not found")
            return
        self._poll_id = GLib.timeout_add_seconds(5, self._poll)
        log.info("display off after %d seconds idle (DPMS)", self.seconds)

    def _poll(self) -> bool:
        idle = self.idle.idle_ms()
        if idle is None:
            return True
        threshold = self.seconds * 1000
        if idle >= threshold and not self._off:
            self._off = True
            try:
                subprocess.run(
                    ["xset", "dpms", "force", "off"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    check=False,
                )
                log.info("display off after %d s idle (DPMS)", self.seconds)
            except Exception:
                log.debug("xset dpms force off failed", exc_info=True)
        elif idle < threshold and self._off:
            self._off = False
        return True

    def stop(self) -> None:
        if self._poll_id is not None:
            GLib.source_remove(self._poll_id)
            self._poll_id = None
        self._off = False
