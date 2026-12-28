"""Minimal XSETTINGS manager.

GTK applications read theme, font and icon settings from the XSETTINGS
selection (``_XSETTINGS_S<screen>``) on the X server. Without a manager they
fall back to the built-in light Adwaita defaults, which is why deshell owns
the selection and publishes the MOTH look (dark Adwaita, font, icon theme)
to every GTK app in the session.

The protocol is small enough to speak directly: create an unmapped window,
own the selection, and store the serialised settings list in the
``_XSETTINGS_SETTINGS`` property. The binary layout is built by
:func:`build_settings`, which is pure Python and unit-testable.
"""

from __future__ import annotations

import ctypes
import logging
import os
import struct

from .config import ThemeConfig

log = logging.getLogger(__name__)

LSB_FIRST = 0
TYPE_INTEGER = 0
TYPE_STRING = 1
TYPE_COLOR = 2


def _pad4(data: bytes) -> bytes:
    return data + b"\x00" * ((4 - len(data) % 4) % 4)


def build_settings(settings: list[tuple[str, object]], serial: int = 1) -> bytes:
    """Serialise settings into the ``_XSETTINGS_SETTINGS`` property format.

    Layout (as parsed by GTK's xsettings-client.c):
    byte order (0 = LSBFirst), 3 pad, serial, number of settings, then for
    each setting: type (CARD16), name length including NUL (CARD16), name
    padded to 4, last-change serial, value.

    Values may be ``int`` (Integer), ``str`` (String) or an ``(r, g, b)``
    tuple of 0-65535 values (Color).
    """
    entries: list[tuple[int, bytes, bytes]] = []
    for name, value in settings:
        if isinstance(value, bool):
            value = 1 if value else 0
        if isinstance(value, int):
            kind = TYPE_INTEGER
            payload = struct.pack("<I", value & 0xFFFFFFFF)
        elif isinstance(value, str):
            kind = TYPE_STRING
            raw = value.encode("utf-8") + b"\x00"
            payload = struct.pack("<I", len(raw)) + _pad4(raw)
        elif isinstance(value, (tuple, list)) and len(value) == 3:
            kind = TYPE_COLOR
            red, green, blue = (int(c) & 0xFFFF for c in value)
            payload = struct.pack("<HHHH", red, green, blue, 0xFFFF)
        else:
            log.warning("xsettings: unsupported value for %s: %r", name, value)
            continue
        entries.append((kind, name.encode("ascii", "replace") + b"\x00", payload))

    out = bytearray()
    out.append(LSB_FIRST)
    out += b"\x00" * 3
    out += struct.pack("<I", serial & 0xFFFFFFFF)
    out += struct.pack("<I", len(entries))

    for kind, name_raw, payload in entries:
        # CARD16 type (low byte), CARD16 name-length (includes the NUL)
        out += struct.pack("<HH", kind, len(name_raw))
        out += _pad4(name_raw)
        out += struct.pack("<I", serial & 0xFFFFFFFF)
        out += payload

    return bytes(out)


def settings_for_theme(theme: ThemeConfig) -> list[tuple[str, object]]:
    """The XSETTINGS list published for a :class:`ThemeConfig`.

    GTK3 has no XSETTINGS name for ``gtk-application-prefer-dark-theme``; it
    selects a dark variant from a ``Name:variant`` theme name instead
    (``gtk-theme-name = "Adwaita:dark"`` loads the built-in dark CSS).
    """
    theme_name = theme.gtk_theme
    if theme.prefer_dark and ":" not in theme_name:
        theme_name = f"{theme_name}:dark"
    return [
        ("Net/ThemeName", theme_name),
        ("Net/IconThemeName", theme.icon_theme),
        ("Gtk/FontName", theme.gtk_font),
        ("Gtk/ApplicationPreferDarkTheme", 1 if theme.prefer_dark else 0),
        ("Net/EnableAnimations", 1),
        ("Gtk/EnableAnimations", 1),
        ("Net/EnableEventSounds", 0),
        ("Net/EnableInputFeedbackSounds", 0),
    ]


def _screen_number() -> int:
    display = os.environ.get("DISPLAY", ":0")
    if "." in display:
        try:
            return int(display.rsplit(".", 1)[1])
        except ValueError:
            return 0
    return 0


class XSettingsManager:
    """Owns ``_XSETTINGS_S<screen>`` and publishes the session settings."""

    def __init__(self) -> None:
        from .x11 import X11

        self._x11_module = None
        self.x11 = X11()
        self._window = 0
        self._serial = 0
        self._selection = f"_XSETTINGS_S{_screen_number()}"
        self.applied = False

    def apply(self, theme: ThemeConfig) -> bool:
        from . import x11 as x11_module
        from .x11 import X11Error

        self._x11_module = x11_module
        self._serial += 1
        data = build_settings(settings_for_theme(theme), self._serial)
        try:
            if not self._window:
                self._window = self.x11.create_window()
            self.x11.set_selection_owner(self._selection, self._window)
            owner = self.x11.selection_owner(self._selection)
            if owner != self._window:
                log.warning(
                    "another XSETTINGS manager owns %s; keeping the defaults",
                    self._selection,
                )
                return False
            buffer = ctypes.create_string_buffer(data, len(data))
            ok = x11_module._lib.XChangeProperty(
                self.x11.display,
                self._window,
                self.x11.atom("_XSETTINGS_SETTINGS"),
                self.x11.atom("_XSETTINGS_SETTINGS"),
                8,
                0,
                ctypes.cast(buffer, ctypes.c_void_p),
                len(data),
            )
            if not ok:
                raise X11Error("XChangeProperty(_XSETTINGS_SETTINGS) failed")
            self.x11.flush()
            self.applied = True
            log.info(
                "xsettings: theme=%s dark=%s font=%s icons=%s",
                theme.gtk_theme,
                theme.prefer_dark,
                theme.gtk_font,
                theme.icon_theme,
            )
            return True
        except Exception:
            log.exception("could not publish XSETTINGS")
            self.applied = False
            return False

    def close(self) -> None:
        try:
            if self._window:
                self.x11.destroy_window(self._window)
                self._window = 0
        except Exception:
            log.debug("xsettings cleanup failed", exc_info=True)
        finally:
            self.x11.close()
