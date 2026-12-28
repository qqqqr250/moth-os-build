"""The small slice of Xlib that GTK3 will not do for us.

GTK handles every pixel; Xlib is only needed for two things on X11:
reserving panel space with ``_NET_WM_STRUT_PARTIAL`` and grabbing global
hotkeys. Both are plain C calls, so ctypes keeps the project dependency-free
(no python-xlib, no dev headers).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging

log = logging.getLogger(__name__)

Display = ctypes.c_void_p
Window = ctypes.c_ulong
Atom = ctypes.c_ulong

PROP_MODE_REPLACE = 0

_lib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")

_lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
_lib.XOpenDisplay.restype = Display
_lib.XCloseDisplay.argtypes = [Display]
_lib.XCloseDisplay.restype = ctypes.c_int
_lib.XInternAtom.argtypes = [Display, ctypes.c_char_p, ctypes.c_int]
_lib.XInternAtom.restype = Atom
_lib.XChangeProperty.argtypes = [
    Display,
    Window,
    Atom,
    Atom,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_int,
]
_lib.XChangeProperty.restype = ctypes.c_int
_lib.XDefaultRootWindow.argtypes = [Display]
_lib.XDefaultRootWindow.restype = Window
_lib.XFlush.argtypes = [Display]
_lib.XFlush.restype = ctypes.c_int
_lib.XSync.argtypes = [Display, ctypes.c_int]
_lib.XSync.restype = ctypes.c_int
_lib.XCreateSimpleWindow.argtypes = [
    Display,
    Window,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
    ctypes.c_uint,
    ctypes.c_uint,
    ctypes.c_ulong,
    ctypes.c_ulong,
]
_lib.XCreateSimpleWindow.restype = Window
_lib.XDestroyWindow.argtypes = [Display, Window]
_lib.XDestroyWindow.restype = ctypes.c_int
_lib.XSetSelectionOwner.argtypes = [Display, Atom, Window, ctypes.c_ulong]
_lib.XSetSelectionOwner.restype = ctypes.c_int
_lib.XGetSelectionOwner.argtypes = [Display, Atom]
_lib.XGetSelectionOwner.restype = Window
_lib.XGrabKeyboard.argtypes = [
    Display,
    Window,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_ulong,
    ctypes.c_ulong,
]
_lib.XGrabKeyboard.restype = ctypes.c_int
_lib.XUngrabKeyboard.argtypes = [Display, ctypes.c_ulong]
_lib.XUngrabKeyboard.restype = ctypes.c_int
_lib.XSendEvent.argtypes = [
    Display,
    Window,
    ctypes.c_int,
    ctypes.c_long,
    ctypes.c_void_p,
]
_lib.XSendEvent.restype = ctypes.c_int

CLIENT_MESSAGE = 33
SUBSTRUCTURE_MASK = (1 << 19) | (1 << 20)


class _XClientMessageData(ctypes.Union):
    _fields_ = [
        ("b", ctypes.c_char * 20),
        ("s", ctypes.c_short * 10),
        ("l", ctypes.c_long * 5),
    ]


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", Display),
        ("window", Window),
        ("message_type", Atom),
        ("format", ctypes.c_int),
        ("data", _XClientMessageData),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xclient", _XClientMessageEvent),
        ("pad", ctypes.c_long * 24),
    ]


class X11Error(RuntimeError):
    """Raised when a raw Xlib call fails."""


class X11:
    """Connection to the display named by ``$DISPLAY``."""

    def __init__(self) -> None:
        self.display = _lib.XOpenDisplay(None)
        if not self.display:
            raise X11Error("cannot open X display (is DISPLAY set?)")
        self.root = _lib.XDefaultRootWindow(self.display)
        self._atoms: dict[str, int] = {}

    # -- atoms ---------------------------------------------------------

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = _lib.XInternAtom(self.display, name.encode(), 0)
        return self._atoms[name]

    # -- properties ----------------------------------------------------

    def set_cardinals(self, window: int, prop: str, values: list[int]) -> None:
        """Replace a CARDINAL/32 property with ``values``."""
        data = (ctypes.c_long * len(values))(*values)
        ok = _lib.XChangeProperty(
            self.display,
            window,
            self.atom(prop),
            self.atom("CARDINAL"),
            32,
            PROP_MODE_REPLACE,
            ctypes.cast(data, ctypes.c_void_p),
            len(values),
        )
        if not ok:
            raise X11Error(f"XChangeProperty({prop}) failed")
        _lib.XFlush(self.display)

    def set_strut_partial(
        self,
        window: int,
        *,
        left: int = 0,
        right: int = 0,
        top: int = 0,
        bottom: int = 0,
        left_start_y: int = 0,
        left_end_y: int = 0,
        right_start_y: int = 0,
        right_end_y: int = 0,
        top_start_x: int = 0,
        top_end_x: int = 0,
        bottom_start_x: int = 0,
        bottom_end_x: int = 0,
    ) -> None:
        """Reserve screen edges so maximized windows stop at the panel."""
        self.set_cardinals(
            window,
            "_NET_WM_STRUT_PARTIAL",
            [
                left,
                right,
                top,
                bottom,
                left_start_y,
                left_end_y,
                right_start_y,
                right_end_y,
                top_start_x,
                top_end_x,
                bottom_start_x,
                bottom_end_x,
            ],
        )
        # Older clients only understand the four-value version.
        self.set_cardinals(window, "_NET_WM_STRUT", [left, right, top, bottom])

    # -- lifecycle -----------------------------------------------------

    def create_window(self, width: int = 1, height: int = 1) -> int:
        """Create a tiny unmapped window (used as an XSETTINGS owner)."""
        window = _lib.XCreateSimpleWindow(
            self.display, self.root, 0, 0, max(1, width), max(1, height), 0, 0, 0
        )
        if not window:
            raise X11Error("XCreateSimpleWindow failed")
        return window

    def destroy_window(self, window: int) -> None:
        if window:
            _lib.XDestroyWindow(self.display, window)

    def set_selection_owner(self, selection: str, window: int, time: int = 0) -> None:
        _lib.XSetSelectionOwner(self.display, self.atom(selection), window, time)
        _lib.XFlush(self.display)

    def selection_owner(self, selection: str) -> int:
        return _lib.XGetSelectionOwner(self.display, self.atom(selection))

    def send_root_message(self, window: int, message: str, data: list[int]) -> None:
        """Send an EWMH ClientMessage about ``window`` to the root window."""
        event = _XEvent()
        event.xclient.type = CLIENT_MESSAGE
        event.xclient.window = window
        event.xclient.message_type = self.atom(message)
        event.xclient.format = 32
        for index in range(min(5, len(data))):
            event.xclient.data.l[index] = int(data[index])
        ok = _lib.XSendEvent(
            self.display, self.root, False, SUBSTRUCTURE_MASK, ctypes.byref(event)
        )
        if not ok:
            raise X11Error(f"XSendEvent({message}) failed")
        _lib.XFlush(self.display)

    def move_resize_window(self, window: int, x: int, y: int, width: int, height: int) -> None:
        """Ask the window manager to move and resize a client window (EWMH)."""
        flags = 0xF << 8  # x, y, width and height are present
        source = 1 << 12  # pager/application source indication
        self.send_root_message(
            window, "_NET_MOVERESIZE_WINDOW", [flags | source, x, y, width, height]
        )

    def flush(self) -> None:
        _lib.XFlush(self.display)

    def close(self) -> None:
        if self.display:
            _lib.XCloseDisplay(self.display)
            self.display = None
