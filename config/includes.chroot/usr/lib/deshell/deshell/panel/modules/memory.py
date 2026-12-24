"""Panel memory-pressure indicator.

Shows used RAM and the zram compression ratio from /proc/meminfo and
/sys/block/zram*/mm_stat. The indicator turns amber when available memory
drops below 20% and red below 10% (earlyoom is set to act at 5%). Clicking
opens a popup with the breakdown, the top memory processes and a button that
drops clean page cache through ``pkexec /usr/bin/mothctl mem drop``.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ... import lowpower  # noqa: E402
from ...meminfo import (  # noqa: E402
    PRESSURE_HOT,
    PRESSURE_OK,
    PRESSURE_WARN,
    detail_lines,
    format_processes,
    indicator_text,
    pressure,
    read_earlyoom_args,
    read_memory,
    bar_text,
    summary_line,
    tooltip,
    top_processes,
)
from ..popup import PanelPopup  # noqa: E402

log = logging.getLogger(__name__)

UPDATE_SECONDS = 5
DIM_SKIP_TICKS = 6  # in Dim mode read /proc only every 6th tick (30 s)
TOP_PROCESSES = 5
PROC_ROOT = "/proc"
CACHE_DROP_CMD = ("pkexec", "/usr/bin/mothctl", "mem", "drop")


def earlyoom_running(proc_root: str | Path = PROC_ROOT) -> bool | None:
    """True/False when /proc can be read, None otherwise (non-Linux hosts)."""
    root = Path(proc_root)
    try:
        entries = list(root.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if name == "earlyoom":
            return True
    return False


class Memory(Gtk.Button):
    def __init__(self, panel) -> None:
        super().__init__()
        self.get_style_context().add_class("panel-button")
        self.get_style_context().add_class("indicator")
        self.set_name("memory-button")
        self.set_can_focus(False)
        self.set_tooltip_text("Memory")
        self.set_no_show_all(True)

        self._level = PRESSURE_OK
        self._popup: PanelPopup | None = None
        self._ticks = 0

        self._icon = Gtk.Image.new_from_icon_name(
            "utilities-system-monitor-symbolic", Gtk.IconSize.MENU
        )
        self._label = Gtk.Label(label="mem --")
        self._label.get_style_context().add_class("indicator-value")
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        content.pack_start(self._icon, False, False, 0)
        content.pack_start(self._label, False, False, 0)
        self.add(content)

        self.connect("clicked", self._on_clicked)

        self._refresh()
        GLib.timeout_add_seconds(UPDATE_SECONDS, self._refresh)

    # -- popup ----------------------------------------------------------

    def _ensure_popup(self) -> PanelPopup:
        if self._popup is not None:
            return self._popup
        popup = PanelPopup(self, "memory-popup")
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("popup-card")
        card.set_size_request(380, -1)

        title = Gtk.Label(label="MOTH // MEMORY")
        title.get_style_context().add_class("popup-title")
        title.set_xalign(0.0)
        card.pack_start(title, False, False, 0)

        self._pop_summary = Gtk.Label(label="")
        self._pop_summary.get_style_context().add_class("indicator-value")
        self._pop_summary.set_xalign(0.0)
        card.pack_start(self._pop_summary, False, False, 0)

        self._pop_bar = Gtk.Label(label="")
        self._pop_bar.get_style_context().add_class("memory-proc")
        self._pop_bar.set_xalign(0.0)
        card.pack_start(self._pop_bar, False, False, 0)

        self._pop_detail = Gtk.Label(label="")
        self._pop_detail.get_style_context().add_class("memory-proc")
        self._pop_detail.set_xalign(0.0)
        self._pop_detail.set_line_wrap(True)
        self._pop_detail.set_max_width_chars(52)
        card.pack_start(self._pop_detail, False, False, 0)

        proc_title = Gtk.Label(label="TOP PROCESSES BY MEMORY")
        proc_title.get_style_context().add_class("popup-title")
        proc_title.set_xalign(0.0)
        card.pack_start(proc_title, False, False, 0)

        self._pop_procs = Gtk.Label(label="")
        self._pop_procs.get_style_context().add_class("memory-proc")
        self._pop_procs.set_xalign(0.0)
        self._pop_procs.set_selectable(False)
        card.pack_start(self._pop_procs, False, False, 0)

        self._pop_status = Gtk.Label(label="")
        self._pop_status.get_style_context().add_class("launcher-hint")
        self._pop_status.set_xalign(0.0)
        self._pop_status.set_line_wrap(True)
        self._pop_status.set_max_width_chars(52)
        self._pop_status.set_no_show_all(True)
        card.pack_start(self._pop_status, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        refresh = Gtk.Button(label="Refresh")
        refresh.connect("clicked", lambda *_: self._refresh())
        drop = Gtk.Button(label="Free Page Cache")
        drop.connect("clicked", self._on_drop_cache)
        buttons.pack_start(refresh, False, False, 0)
        buttons.pack_end(drop, False, False, 0)
        card.pack_start(buttons, False, False, 0)

        card.show_all()
        self._pop_status.hide()

        popup.set_card(card)
        self._popup = popup
        return popup

    def _render_popup(self, state) -> None:
        if self._popup is None:
            return
        eo_args = read_earlyoom_args()
        eo_running = earlyoom_running()
        self._pop_summary.set_text(summary_line(state))
        self._pop_bar.set_text(bar_text(state))
        self._pop_detail.set_text(
            "\n".join(detail_lines(state, eo_running, eo_args))
        )
        procs = top_processes(PROC_ROOT, TOP_PROCESSES)
        self._pop_procs.set_text(format_processes(procs, max_name=34))

    # -- refresh --------------------------------------------------------

    def _refresh(self) -> bool:
        # Dim / Low-Power mode: keep the indicator but poll /proc far less.
        self._ticks += 1
        if lowpower.is_dim() and self._ticks % DIM_SKIP_TICKS != 0:
            return True
        state = read_memory()
        if state is None:
            self.set_no_show_all(True)
            self.hide()
            return True

        self.set_no_show_all(False)
        self.show_all()

        self._label.set_text(indicator_text(state))
        self.set_tooltip_text(
            tooltip(state, earlyoom_running(), read_earlyoom_args())
        )

        level = pressure(state)
        if level != self._level:
            ctx = self.get_style_context()
            for name in ("memory-ok", "memory-warn", "memory-hot"):
                ctx.remove_class(name)
            ctx.add_class(
                {
                    PRESSURE_OK: "memory-ok",
                    PRESSURE_WARN: "memory-warn",
                    PRESSURE_HOT: "memory-hot",
                }[level]
            )
            self._level = level

        if self._popup is not None and self._popup.is_open:
            self._render_popup(state)
        return True

    # -- actions --------------------------------------------------------

    def _on_clicked(self, *_args) -> None:
        popup = self._ensure_popup()
        state = read_memory()
        if state is not None:
            self._render_popup(state)
        popup.toggle()

    def _on_drop_cache(self, *_args) -> None:
        self._pop_status.set_no_show_all(False)
        try:
            subprocess.Popen(
                list(CACHE_DROP_CMD),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            log.warning("could not run mothctl mem drop: %s", exc)
            self._pop_status.set_text(
                "Could not start pkexec /usr/bin/mothctl mem drop"
            )
            self._pop_status.show()
            return
        self._pop_status.set_text(
            "Asked mothctl to drop clean page cache; memory updates in a moment."
        )
        self._pop_status.show()
        GLib.timeout_add(1500, self._refresh)

    def open_popup(self) -> None:
        if self._popup is None or not self._popup.is_open:
            self._on_clicked()
