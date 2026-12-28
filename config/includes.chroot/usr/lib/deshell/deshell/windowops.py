"""Window management helpers: tiling, workspace moves and the overview.

Tiling uses EWMH ``_NET_MOVERESIZE_WINDOW`` messages to Openbox; the active
window, workspaces and window lists come from libwnck (already used by the
panel's task list and workspace switcher). The overview is a fullscreen grid
of workspaces with their windows; clicking a window or a desktop switches to
it, Esc closes, 1-9 jump to a desktop.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Wnck", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk, Pango, Wnck  # noqa: E402

log = logging.getLogger(__name__)


def tile_geometry(
    area: tuple[int, int, int, int], mode: str
) -> tuple[int, int, int, int]:
    """Split ``(x, y, width, height)`` for a tile mode."""
    x, y, width, height = (int(v) for v in area)
    half_w = width // 2
    half_h = height // 2
    if mode == "left":
        return x, y, half_w, height
    if mode == "right":
        return x + half_w, y, width - half_w, height
    if mode == "top":
        return x, y, width, half_h
    if mode == "bottom":
        return x, y + half_h, width, height - half_h
    if mode == "max":
        return x, y, width, height
    raise ValueError(f"unknown tile mode: {mode}")


def _wnck_screen():
    try:
        screen = Wnck.Screen.get_default()
        if screen is not None:
            try:
                screen.force_update()
            except Exception:
                pass
        return screen
    except Exception:
        log.debug("libwnck screen unavailable", exc_info=True)
        return None


class WindowOps:
    def __init__(self, x11, work_area) -> None:
        # work_area() returns the free screen rectangle (x, y, width, height)
        # between the panel and the screen edges.
        self.x11 = x11
        self.work_area = work_area

    def active_window(self):
        screen = _wnck_screen()
        if screen is None:
            return None
        try:
            return screen.get_active_window()
        except Exception:
            return None

    def tile(self, mode: str) -> bool:
        window = self.active_window()
        if window is None:
            return False
        try:
            if window.is_fullscreen():
                window.set_fullscreen(False)
            if window.is_maximized():
                window.unmaximize()
            x, y, width, height = tile_geometry(self.work_area(), mode)
            self.x11.move_resize_window(window.get_xid(), x, y, width, height)
            return True
        except Exception:
            log.exception("could not tile the active window (%s)", mode)
            return False

    def maximize(self) -> bool:
        window = self.active_window()
        if window is None:
            return False
        try:
            if window.is_maximized():
                window.unmaximize()
            else:
                window.maximize()
            return True
        except Exception:
            log.exception("could not toggle maximize")
            return False

    def minimize(self) -> bool:
        window = self.active_window()
        if window is None:
            return False
        try:
            if window.is_maximized():
                window.unmaximize()
            else:
                window.minimize()
            return True
        except Exception:
            log.exception("could not minimize the active window")
            return False

    def move_workspace(self, delta: int) -> bool:
        screen = _wnck_screen()
        window = self.active_window()
        if screen is None or window is None:
            return False
        try:
            count = screen.get_workspace_count()
            if count <= 1:
                return False
            workspace = window.get_workspace() or screen.get_active_workspace()
            if workspace is None:
                return False
            target_index = (workspace.get_number() + delta) % count
            target = screen.get_workspace(target_index)
            if target is None:
                return False
            window.move_to_workspace(target)
            target.activate(0)
            return True
        except Exception:
            log.exception("could not move the window to another workspace")
            return False


class WorkspaceOverview(Gtk.Window):
    """Fullscreen grid of workspaces with their open windows."""

    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_name("overview")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(True)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        self.connect("key-press-event", self._on_key)
        self.connect("delete-event", lambda *_a: self.close_overview() or True)
        self._built = False

    @property
    def is_open(self) -> bool:
        return self.get_visible()

    def toggle(self) -> None:
        if self.is_open:
            self.close_overview()
        else:
            self.open()

    def open(self) -> None:
        old = self.get_child()
        if old is not None:
            self.remove(old)
            old.destroy()
        self._build()
        screen = self.get_screen()
        self.set_default_size(screen.get_width(), screen.get_height())
        self.move(0, 0)
        self.show_all()
        self.present()

    def close_overview(self) -> None:
        if self.is_open:
            self.hide()

    def _build(self) -> None:
        screen = _wnck_screen()
        count = max(1, screen.get_workspace_count()) if screen is not None else 1
        try:
            active = screen.get_active_workspace() if screen is not None else None
        except Exception:
            active = None

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_border_width(40)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_halign(Gtk.Align.CENTER)

        title = Gtk.Label(label="MOTH // WORKSPACES")
        title.get_style_context().add_class("overview-title")
        title.set_xalign(0.0)
        outer.pack_start(title, False, False, 0)

        grid = Gtk.Grid(column_spacing=14, row_spacing=14)
        grid.set_column_homogeneous(True)
        grid.set_row_homogeneous(True)
        cols = 2 if count > 1 else 1

        for index in range(count):
            try:
                workspace = screen.get_workspace(index) if screen is not None else None
            except Exception:
                workspace = None
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.get_style_context().add_class("overview-card")
            card.set_size_request(360, -1)
            if workspace is not None and active is not None and workspace == active:
                card.get_style_context().add_class("active")
            name = ""
            if workspace is not None:
                try:
                    name = workspace.get_name() or ""
                except Exception:
                    name = ""
            header = Gtk.Label(label=f"Desktop {index + 1}  {name}".strip())
            header.set_xalign(0.0)
            header.get_style_context().add_class("overview-ws")
            card.pack_start(header, False, False, 0)

            windows = []
            if workspace is not None:
                try:
                    windows = [
                        window
                        for window in workspace.get_windows()
                        if window.get_window_type() == Wnck.WindowType.NORMAL
                        and not window.is_skip_tasklist()
                    ]
                except Exception:
                    windows = []
            if not windows:
                empty = Gtk.Label(label="Empty")
                empty.set_xalign(0.0)
                empty.get_style_context().add_class("overview-empty")
                card.pack_start(empty, False, False, 0)
            for window in windows:
                card.pack_start(self._window_button(window), False, False, 0)

            switch = Gtk.Button(label=f"Switch to desktop {index + 1}")
            switch.set_relief(Gtk.ReliefStyle.NONE)
            switch.get_style_context().add_class("overview-switch")
            switch.connect(
                "clicked",
                lambda _b, ws=workspace: self._activate_workspace(ws),
            )
            card.pack_end(switch, False, False, 0)
            grid.attach(card, index % cols, index // cols, 1, 1)

        outer.pack_start(grid, True, True, 0)
        hint = Gtk.Label(label="Esc closes  ·  1-9 switch desktop")
        hint.set_xalign(0.0)
        hint.get_style_context().add_class("overview-hint")
        outer.pack_start(hint, False, False, 0)
        self.add(outer)
        self._built = True

    def _window_button(self, window) -> Gtk.Button:
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("overview-window")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        image = None
        try:
            icon = window.get_icon()
            if icon is not None:
                size = max(icon.get_width(), icon.get_height()) or 1
                if size != 20:
                    icon = icon.scale_simple(
                        20, 20, GdkPixbuf.InterpType.BILINEAR
                    )
                image = Gtk.Image.new_from_pixbuf(icon)
        except Exception:
            image = None
        if image is None:
            image = Gtk.Image.new_from_icon_name(
                "application-x-executable", Gtk.IconSize.MENU
            )
        label = Gtk.Label(label=window.get_name() or "")
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_xalign(0.0)
        label.set_max_width_chars(30)
        row.pack_start(image, False, False, 0)
        row.pack_start(label, True, True, 0)
        button.add(row)
        button.connect(
            "clicked", lambda _b, win=window: self._activate_window(win)
        )
        return button

    def _activate_window(self, window) -> None:
        try:
            window.activate(0)
        except Exception:
            log.exception("could not activate window from the overview")
        self.close_overview()

    def _activate_workspace(self, workspace) -> None:
        try:
            if workspace is not None:
                workspace.activate(0)
        except Exception:
            log.exception("could not switch workspace from the overview")
        self.close_overview()

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.close_overview()
            return True
        if Gdk.KEY_1 <= event.keyval <= Gdk.KEY_9:
            index = int(event.keyval - Gdk.KEY_1)
            screen = _wnck_screen()
            if screen is not None:
                try:
                    workspace = screen.get_workspace(index)
                except Exception:
                    workspace = None
                if workspace is not None:
                    self._activate_workspace(workspace)
                    return True
        return False
