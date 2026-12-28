"""Desktop icons and the desktop context menu.

The desktop window shows Home, Trash and the contents of the user's Desktop
folder (``XDG_DESKTOP_DIR``). Icons are arranged in columns from the top-left
and re-flow when the screen or the panel geometry changes; the folder is
watched with a :class:`Gio.FileMonitor` so new files appear at once.

Double-clicking activates an item (folder in PCManFM, files with their
default application, Trash in PCManFM's trash view). Right-clicking an icon
opens a small menu (Open, Open With..., Rename, Move to Trash, Properties)
and right-clicking the desktop opens the session menu.
"""

from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gio", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import trash  # noqa: E402
from .actions import PCManFM, spawn  # noqa: E402
from .config import DesktopConfig, ThemeConfig  # noqa: E402

log = logging.getLogger(__name__)

MARGIN = 16
CELL_GAP = 8
LABEL_CHARS = 14


@dataclass
class DesktopItem:
    kind: str  # "home", "trash" or "file"
    name: str
    path: str = ""
    uri: str = ""
    icon: object | None = None  # GIcon for files


def desktop_dir() -> Path:
    special = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
    return Path(special) if special else Path.home() / "Desktop"


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


class DesktopIcons(Gtk.Fixed):
    def __init__(
        self,
        cfg: DesktopConfig,
        theme: ThemeConfig,
        actions,
        window: Gtk.Window,
        top_offset: int = 0,
        bottom_offset: int = 0,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.theme = theme
        self.actions = actions
        self.window = window
        self.top_offset = top_offset
        self.bottom_offset = bottom_offset

        self._items: list[DesktopItem] = []
        self._buttons: list[Gtk.Button] = []
        self._labels: list[Gtk.Label] = []
        self._selected: Gtk.Button | None = None
        self._menus: list[Gtk.Menu] = []
        self._monitor = None
        self._reload_id: int | None = None
        self._cell_w = 96
        self._cell_h = 100
        self._last_size = (0, 0)

        self._dir = desktop_dir()
        self._start_monitor()
        self.refresh()

    # -- model ---------------------------------------------------------

    def _start_monitor(self) -> None:
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            monitor = Gio.File.new_for_path(str(self._dir)).monitor_directory(
                Gio.FileMonitorFlags.NONE, None
            )
            monitor.connect("changed", self._on_dir_changed)
            self._monitor = monitor
        except Exception:
            log.debug("cannot monitor %s", self._dir, exc_info=True)

    def _on_dir_changed(self, *_args) -> None:
        if self._reload_id is None:
            self._reload_id = GLib.timeout_add(250, self._reload)

    def _reload(self) -> bool:
        self._reload_id = None
        self.refresh()
        return False

    def _load_items(self) -> list[DesktopItem]:
        items: list[DesktopItem] = []
        if self.cfg.show_home:
            items.append(
                DesktopItem(
                    kind="home",
                    name="Home",
                    path=str(Path.home()),
                    uri=Path.home().as_uri(),
                )
            )
        if self.cfg.show_trash:
            items.append(
                DesktopItem(
                    kind="trash",
                    name="Trash",
                    path=str(trash.trash_dir()),
                    uri="trash:///",
                )
            )
        try:
            entries = sorted(
                self._dir.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.casefold()),
            )
        except OSError:
            entries = []
        for path in entries:
            if path.name.startswith("."):
                continue
            icon = None
            try:
                info = Gio.File.new_for_path(str(path)).query_info(
                    "standard::icon", Gio.FileQueryInfoFlags.NONE, None
                )
                icon = info.get_icon()
            except Exception:
                icon = None
            items.append(
                DesktopItem(
                    kind="file",
                    name=path.name,
                    path=str(path),
                    uri=path.as_uri(),
                    icon=icon,
                )
            )
        return items

    # -- widgets -------------------------------------------------------

    def _icon_size(self) -> int:
        return max(24, int(self.cfg.icon_size))

    def refresh(self) -> None:
        self._items = self._load_items() if self.cfg.icons else []
        for button in self._buttons:
            self.remove(button)
            button.destroy()
        self._buttons.clear()
        self._labels.clear()
        self._selected = None

        size = self._icon_size()
        for item in self._items:
            button = self._make_button(item, size)
            self._buttons.append(button)
            self.put(button, 0, 0)
        self.show_all()
        self.relayout(*self._last_size)

    def _make_button(self, item: DesktopItem, size: int) -> Gtk.Button:
        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_can_focus(False)
        button.get_style_context().add_class("desktop-icon")
        button.set_size_request(size + 56, size + 48)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_valign(Gtk.Align.CENTER)
        image = self._make_image(item, size)
        box.pack_start(image, False, False, 0)
        label = Gtk.Label(label=item.name)
        label.get_style_context().add_class("desktop-icon-label")
        label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        label.set_max_width_chars(LABEL_CHARS)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_lines(2)
        label.set_yalign(0.0)
        box.pack_start(label, False, False, 0)
        button.add(box)
        button._item = item  # type: ignore[attr-defined]
        button._label = label  # type: ignore[attr-defined]

        button.connect("button-press-event", self._on_item_button)
        return button

    def _make_image(self, item: DesktopItem, size: int) -> Gtk.Image:
        if item.kind == "home":
            image = Gtk.Image.new_from_icon_name(
                "user-home", Gtk.IconSize.DIALOG
            )
        elif item.kind == "trash":
            image = Gtk.Image.new_from_icon_name(
                "user-trash", Gtk.IconSize.DIALOG
            )
        elif item.icon is not None:
            image = Gtk.Image.new_from_gicon(item.icon, Gtk.IconSize.DIALOG)
        else:
            image = Gtk.Image.new_from_icon_name(
                "text-x-generic", Gtk.IconSize.DIALOG
            )
        image.set_pixel_size(size)
        return image

    # -- layout --------------------------------------------------------

    def relayout(self, width: int, height: int) -> None:
        if width > 0 and height > 0:
            self._last_size = (width, height)
        width, height = self._last_size
        if width <= 0 or height <= 0 or not self._buttons:
            return
        size = self._icon_size()
        self._cell_w = max(96, size + 60)
        self._cell_h = max(92, size + 56)
        top = self.top_offset + MARGIN
        bottom = self.bottom_offset + MARGIN
        rows = max(1, (height - top - bottom) // self._cell_h)
        for index, button in enumerate(self._buttons):
            col = index // rows
            row = index % rows
            self.move(button, MARGIN + col * self._cell_w, top + row * self._cell_h)

    # -- selection -----------------------------------------------------

    def _select(self, button: Gtk.Button | None) -> None:
        if self._selected is button:
            return
        if self._selected is not None:
            self._style_selected(self._selected, False)
        self._selected = button
        if button is not None:
            self._style_selected(button, True)

    @staticmethod
    def _style_selected(button: Gtk.Button, selected: bool) -> None:
        context = button.get_style_context()
        label = getattr(button, "_label", None)
        if selected:
            context.add_class("selected")
            if label is not None:
                label.get_style_context().add_class("selected")
        else:
            context.remove_class("selected")
            if label is not None:
                label.get_style_context().remove_class("selected")

    def clear_selection(self) -> None:
        self._select(None)

    # -- events --------------------------------------------------------

    def _on_item_button(self, button: Gtk.Button, event) -> bool:
        item: DesktopItem = button._item  # type: ignore[attr-defined]
        if event.button == 1:
            if event.type == Gdk.EventType._2BUTTON_PRESS:
                self._select(button)
                self._activate(item)
                return True
            if event.type == Gdk.EventType.BUTTON_PRESS:
                self._select(button)
                return True
            return False
        if event.button == 3:
            self._select(button)
            self._show_item_menu(button, item, event)
            return True
        return False

    def handle_desktop_button(self, event) -> bool:
        """Called by the desktop window for clicks on empty space."""
        if event.button == 3:
            self._show_desktop_menu(event)
            return True
        if event.button == 1:
            self.clear_selection()
        return False

    # -- activation ----------------------------------------------------

    def _activate(self, item: DesktopItem) -> None:
        if item.kind == "home":
            self.actions.open_files(str(Path.home()))
            return
        if item.kind == "trash":
            if not spawn([PCManFM, "trash:///"]):
                self.actions.open_files(item.path)
            return
        path = Path(item.path)
        if path.is_dir():
            self.actions.open_files(str(path))
            return
        try:
            context = Gdk.AppLaunchContext()
            context.set_timestamp(Gtk.get_current_event_time())
            Gio.AppInfo.launch_default_for_uri(item.uri, context)
        except Exception:
            log.info("no default application for %s; asking the user", item.path)
            self._open_with(item)

    def _open_with(self, item: DesktopItem) -> None:
        gfile = Gio.File.new_for_path(item.path)
        content_type = "application/octet-stream"
        try:
            info = gfile.query_info(
                "standard::content-type", Gio.FileQueryInfoFlags.NONE, None
            )
            content_type = info.get_content_type() or content_type
        except Exception:
            pass
        parent = self.window
        try:
            dialog = Gtk.AppChooserDialog.new_for_content(
                parent,
                Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT,
                gfile,
                content_type,
            )
            response = dialog.run()
            app_info = dialog.get_app_info() if response == Gtk.ResponseType.OK else None
            dialog.destroy()
            if app_info is not None:
                context = Gdk.AppLaunchContext()
                context.set_timestamp(Gtk.get_current_event_time())
                app_info.launch([gfile], context)
        except Exception:
            log.exception("open with failed for %s", item.path)
            self._error("Cannot open file", f"No application is available for {item.name}.")

    # -- item actions --------------------------------------------------

    def _rename(self, item: DesktopItem) -> None:
        dialog = Gtk.Dialog(
            title="Rename",
            transient_for=self.window,
            modal=True,
        )
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Rename", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        label = Gtk.Label(label="New name:")
        label.set_xalign(0.0)
        entry = Gtk.Entry()
        entry.set_text(item.name)
        entry.set_activates_default(True)
        entry.select_region(0, -1)
        area.pack_start(label, False, False, 0)
        area.pack_start(entry, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        new_name = entry.get_text().strip()
        dialog.destroy()
        if response != Gtk.ResponseType.OK or not new_name or new_name == item.name:
            return
        if "/" in new_name or new_name in (".", ".."):
            self._error("Invalid name", "A file name cannot contain '/'.")
            return
        try:
            Gio.File.new_for_path(item.path).set_display_name(new_name, None)
        except Exception as exc:
            self._error("Rename failed", str(exc))
        self.refresh()

    def _move_to_trash(self, item: DesktopItem) -> None:
        if not trash.trash_path(item.path):
            self._error("Could not move to trash", f"{item.name} was not moved.")
        self.refresh()

    def _properties(self, item: DesktopItem) -> None:
        path = Path(item.path)
        rows: list[tuple[str, str]] = [("Name", item.name)]
        try:
            info = Gio.File.new_for_path(item.path).query_info(
                "standard::type,standard::size,standard::content-type,time::modified",
                Gio.FileQueryInfoFlags.NONE,
                None,
            )
            if info.get_file_type() == Gio.FileType.DIRECTORY:
                rows.append(("Type", "Folder"))
            else:
                content_type = info.get_content_type() or "File"
                rows.append(("Type", content_type))
                rows.append(("Size", human_size(info.get_size())))
            modified = info.get_modification_date_time()
            if modified is not None:
                rows.append(
                    ("Modified", modified.format("%Y-%m-%d %H:%M"))
                )
        except Exception:
            pass
        rows.append(("Location", str(path.parent)))

        dialog = Gtk.Dialog(
            title=f"{item.name} — Properties",
            transient_for=self.window,
            modal=True,
        )
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        area = dialog.get_content_area()
        area.set_border_width(16)
        area.set_spacing(8)
        grid = Gtk.Grid(column_spacing=18, row_spacing=6)
        for row, (key, value) in enumerate(rows):
            key_label = Gtk.Label(label=key)
            key_label.set_xalign(0.0)
            key_label.get_style_context().add_class("dim-label")
            value_label = Gtk.Label(label=value)
            value_label.set_xalign(0.0)
            value_label.set_selectable(True)
            value_label.set_line_wrap(True)
            value_label.set_max_width_chars(46)
            grid.attach(key_label, 0, row, 1, 1)
            grid.attach(value_label, 1, row, 1, 1)
        area.pack_start(grid, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def _error(self, title: str, detail: str) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(detail)
        dialog.run()
        dialog.destroy()

    # -- menus ---------------------------------------------------------

    def _new_menu(self) -> Gtk.Menu:
        menu = Gtk.Menu()
        menu.get_style_context().add_class("desktop-menu")
        self._menus.append(menu)
        if len(self._menus) > 8:
            self._menus = self._menus[-8:]
        return menu

    def _add_item(self, menu: Gtk.Menu, label: str, callback) -> None:
        item = Gtk.MenuItem(label=label)
        item.connect("activate", lambda _w: callback())
        menu.append(item)

    def _add_separator(self, menu: Gtk.Menu) -> None:
        menu.append(Gtk.SeparatorMenuItem())

    def _show_item_menu(self, button: Gtk.Button, item: DesktopItem, event) -> None:
        menu = self._new_menu()
        self._add_item(menu, "Open", lambda: self._activate(item))
        if item.kind == "file":
            self._add_item(menu, "Open With…", lambda: self._open_with(item))
            self._add_separator(menu)
            self._add_item(menu, "Rename…", lambda: self._rename(item))
            self._add_item(menu, "Move to Trash", lambda: self._move_to_trash(item))
            self._add_separator(menu)
            self._add_item(menu, "Properties", lambda: self._properties(item))
        else:
            self._add_separator(menu)
            self._add_item(menu, "Properties", lambda: self._properties(item))
        menu.show_all()
        menu.popup_at_pointer(event)

    def _create_folder(self) -> None:
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._error("Cannot create folder", str(exc))
            return
        name = "New Folder"
        counter = 1
        while (self._dir / name).exists():
            counter += 1
            name = f"New Folder {counter}"
        try:
            (self._dir / name).mkdir()
        except OSError as exc:
            self._error("Cannot create folder", str(exc))
            return
        self.refresh()
        # Offer to rename the fresh folder straight away.
        for index, candidate in enumerate(self._items):
            if candidate.kind == "file" and candidate.path == str(self._dir / name):
                if index < len(self._buttons):
                    self._select(self._buttons[index])
                    self._rename(candidate)
                break

    def _show_desktop_menu(self, event) -> None:
        actions = self.actions
        menu = self._new_menu()
        self._add_item(menu, "Open Terminal", actions.open_terminal)
        self._add_item(menu, "Files", actions.open_files)
        self._add_item(menu, "Applications", actions.open_launcher)
        self._add_separator(menu)
        self._add_item(menu, "New Folder", self._create_folder)
        self._add_item(menu, "Change Wallpaper…", lambda: actions.open_settings("appearance"))
        self._add_item(menu, "Display Settings…", lambda: actions.open_settings("display"))
        self._add_item(menu, "Settings", lambda: actions.open_settings())
        self._add_separator(menu)
        self._add_item(menu, "Lock Screen", actions.lock)
        self._add_item(menu, "Log Out…", actions.log_out)
        self._add_item(menu, "Restart…", actions.restart)
        self._add_item(menu, "Shut Down…", actions.shut_down)
        menu.show_all()
        menu.popup_at_pointer(event)

    def shutdown(self) -> None:
        if self._reload_id is not None:
            GLib.source_remove(self._reload_id)
            self._reload_id = None
        if self._monitor is not None:
            try:
                self._monitor.cancel()
            except Exception:
                pass
            self._monitor = None
        self._menus.clear()
