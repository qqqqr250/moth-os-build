"""Screenshots: full screen, delayed and region selection.

The tool captures the root window with Gdk, saves a PNG to the user's
Pictures folder and (when running inside the shell) also puts it on the
clipboard. Region mode shows a fullscreen selector with the screenshot dimmed
underneath; drag to pick a rectangle, Esc cancels.
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

log = logging.getLogger(__name__)


def pictures_dir() -> Path:
    special = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    return Path(special) if special else Path.home()


def save_pixbuf(pixbuf) -> Path:
    directory = pictures_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    target = directory / f"Screenshot from {stamp}.png"
    counter = 1
    while target.exists():
        target = directory / f"Screenshot from {stamp}-{counter}.png"
        counter += 1
    pixbuf.savev(str(target), "png", [], [])
    return target


def copy_to_clipboard(pixbuf) -> None:
    try:
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_image(pixbuf)
    except Exception:
        log.debug("could not copy screenshot to the clipboard", exc_info=True)


def capture_root():
    root = Gdk.get_default_root_window()
    if root is None:
        raise RuntimeError("no root window")
    width, height = root.get_width(), root.get_height()
    if width <= 0 or height <= 0:
        raise RuntimeError("screen has no size")
    pixbuf = Gdk.pixbuf_get_from_window(root, 0, 0, width, height)
    if pixbuf is None:
        raise RuntimeError("could not capture the screen")
    return pixbuf


class RegionSelector(Gtk.Window):
    """Fullscreen overlay to drag a screenshot rectangle."""

    def __init__(self, background, on_done) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._bg = background
        self._on_done = on_done
        self._start: tuple[int, int] | None = None
        self._rect: tuple[int, int, int, int] | None = None
        self._done = False

        self.set_name("region-selector")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(True)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        self.set_default_size(background.get_width(), background.get_height())
        self.move(0, 0)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("button-release-event", self._on_release)
        self.connect("key-press-event", self._on_key)
        self.connect("delete-event", lambda *_a: self._cancel() or True)

    # -- painting ------------------------------------------------------

    def _on_draw(self, _widget, cr) -> bool:
        cr.save()
        Gdk.cairo_set_source_pixbuf(cr, self._bg, 0, 0)
        cr.paint()
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.42)
        cr.paint()
        rect = self._rect
        if rect is not None and rect[2] > 0 and rect[3] > 0:
            x, y, width, height = rect
            cr.save()
            cr.rectangle(x, y, width, height)
            cr.clip()
            Gdk.cairo_set_source_pixbuf(cr, self._bg, 0, 0)
            cr.paint()
            cr.restore()
            cr.set_source_rgb(1.0, 0.71, 0.33)
            cr.set_line_width(2.0)
            cr.rectangle(x + 0.5, y + 0.5, max(1, width - 1), max(1, height - 1))
            cr.stroke()
            label = f"{width} \u00d7 {height}"
            cr.set_font_size(13.0)
            extents = cr.text_extents(label)
            box_x = x + 6
            box_y = max(0, y - extents.height - 14)
            cr.set_source_rgba(0.06, 0.07, 0.09, 0.9)
            cr.rectangle(
                box_x, box_y, extents.width + 14, extents.height + 10
            )
            cr.fill()
            cr.set_source_rgb(1.0, 0.71, 0.33)
            cr.move_to(box_x + 7, box_y + extents.height + 4)
            cr.show_text(label)
        else:
            cr.set_source_rgba(0.9, 0.91, 0.93, 0.85)
            cr.set_font_size(15.0)
            text = "Drag to select an area  \u00b7  Esc cancels"
            extents = cr.text_extents(text)
            cr.move_to(
                (self._bg.get_width() - extents.width) / 2.0,
                self._bg.get_height() / 2.0,
            )
            cr.show_text(text)
        cr.restore()
        return False

    # -- events --------------------------------------------------------

    def _update_rect(self, x: int, y: int) -> None:
        if self._start is None:
            return
        x0, y0 = self._start
        left, top = min(x0, x), min(y0, y)
        width, height = abs(x - x0), abs(y - y0)
        max_w = self._bg.get_width()
        max_h = self._bg.get_height()
        left = max(0, min(left, max_w - 1))
        top = max(0, min(top, max_h - 1))
        width = min(width, max_w - left)
        height = min(height, max_h - top)
        self._rect = (left, top, width, height)
        self.queue_draw()

    def _on_press(self, _widget, event) -> bool:
        if event.button != 1:
            return False
        self._start = (int(event.x), int(event.y))
        self._rect = (self._start[0], self._start[1], 0, 0)
        return True

    def _on_motion(self, _widget, event) -> bool:
        if self._start is not None and event.state & Gdk.ModifierType.BUTTON1_MASK:
            self._update_rect(int(event.x), int(event.y))
        return True

    def _on_release(self, _widget, event) -> bool:
        if self._start is None or event.button != 1:
            return False
        self._update_rect(int(event.x), int(event.y))
        rect = self._rect
        if rect is None or rect[2] < 5 or rect[3] < 5:
            self._cancel()
            return True
        x, y, width, height = rect
        self._done = True
        cropped = self._bg.new_subpixbuf(x, y, width, height)
        callback = self._on_done
        self._on_done = None
        self.destroy()
        if callback is not None:
            callback(cropped)
        return True

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._cancel()
            return True
        return False

    def _cancel(self) -> None:
        if self._done:
            return
        self._done = True
        callback = self._on_done
        self._on_done = None
        self.destroy()
        if callback is not None:
            callback(None)


class ScreenshotTool:
    def __init__(self, on_done=None, copy: bool = True) -> None:
        self.on_done = on_done
        self.copy = copy
        self._clipboard_ref = None
        self._selector: RegionSelector | None = None
        self._delay_id: int | None = None

    def capture(self, region: bool = False, delay: int = 0) -> None:
        if delay and int(delay) > 0:
            self._delay_id = GLib.timeout_add_seconds(
                int(delay), self._after_delay, bool(region)
            )
        else:
            self._begin(bool(region))

    def _after_delay(self, region: bool) -> bool:
        self._delay_id = None
        self._begin(region)
        return False

    def _begin(self, region: bool) -> None:
        try:
            background = capture_root()
        except Exception:
            log.exception("screenshot capture failed")
            self._finish(None)
            return
        if not region:
            self._complete(background)
            return
        try:
            self._selector = RegionSelector(background, self._on_region)
            self._selector.show_all()
            self._selector.present()
        except Exception:
            log.exception("region selector failed")
            self._selector = None
            self._finish(None)

    def _on_region(self, pixbuf) -> None:
        self._selector = None
        if pixbuf is None:
            self._finish(None)
        else:
            self._complete(pixbuf)

    def _complete(self, pixbuf) -> None:
        try:
            target = save_pixbuf(pixbuf)
        except Exception:
            log.exception("could not save screenshot")
            self._finish(None)
            return
        if self.copy:
            self._clipboard_ref = pixbuf
            copy_to_clipboard(pixbuf)
        log.info("screenshot saved to %s", target)
        self._finish(target)

    def _finish(self, path) -> None:
        if self.on_done is not None:
            try:
                self.on_done(path)
            except Exception:
                log.exception("screenshot callback failed")


def run_cli(region: bool = False, delay: int = 0) -> int:
    """Standalone screenshot (``deshell --screenshot``); returns an exit code."""
    Gtk.init(None)
    result = {"code": 1}

    def done(path) -> None:
        result["code"] = 0 if path else 1
        GLib.idle_add(Gtk.main_quit)

    tool = ScreenshotTool(on_done=done, copy=False)
    tool.capture(region=region, delay=delay)
    if delay <= 0 and not region:
        return int(result["code"])
    Gtk.main()
    return int(result["code"])
