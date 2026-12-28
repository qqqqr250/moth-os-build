"""CSS generation and installation.

GTK3 styles everything through CSS; keeping the palette in one template means
the config file can recolour the whole shell without touching widget code.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from .config import ThemeConfig  # noqa: E402

CSS_TEMPLATE = """\
#panel {{
    background-color: {background};
    color: {foreground};
    font-family: "{font_family}";
    font-size: {font_size};
    border-bottom: 1px solid {border};
}}

#panel.bottom {{
    border-bottom: none;
    border-top: 1px solid {border};
}}

.panel-module {{
    padding: 0 6px;
}}

/* Flat, theme-independent buttons. Adwaita's gradients and shadows are
   explicitly cleared so the bar keeps a single visual language. */
.panel-button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
    padding: 1px 8px;
    min-height: 0;
    min-width: 0;
    border-radius: 8px;
}}

.panel-button:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

.panel-button:active {{
    background-color: rgba(255, 255, 255, 0.14);
}}

#launcher-button {{
    padding: 3px 8px;
}}

.ws-pill {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    font-weight: 600;
    padding: 1px 8px;
    border-radius: 2px;
    color: {muted};
}}

.ws-pill.active {{
    background-color: {accent};
    color: #0e1016;
}}

.task-button {{
    padding: 1px 8px;
}}

.task-button.active {{
    background-color: {accent_soft};
}}

.task-button.minimized {{
    opacity: 0.55;
}}

#clock {{
    color: {foreground};
    font-family: "DejaVu Sans Mono";
    font-size: 9.5pt;
    font-weight: 500;
}}

#launcher {{
    /* Opaque rather than translucent: without a blur-behind compositor,
       alpha here only leaks hard window edges through the card. */
    background-color: #0f1117;
    border: 1px solid {accent_dim};
    border-radius: 6px;
}}

.launcher-entry {{
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 4px;
    padding: 8px 12px;
    color: {foreground};
    min-height: 0;
}}

.launcher-entry:focus {{
    border-color: {accent};
}}

.launcher-item {{
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 8px 4px;
}}

.launcher-item:hover {{
    background-color: rgba(255, 255, 255, 0.06);
}}

.launcher-item:selected {{
    background-color: {accent_soft};
    border-color: {accent_dim};
}}

.launcher-label {{
    font-size: 9pt;
    color: {foreground};
}}

.launcher-empty {{
    color: {muted};
    font-size: 10pt;
    padding: 10px 4px;
}}

/* Restrained retro labels: monospace, wide tracking, amber for warnings. */
.launcher-brand {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    color: {accent};
}}

.launcher-mode {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    color: {muted};
}}

.launcher-mode.weak,
.launcher-mode.offline {{
    color: {accent};
}}

.launcher-hint {{
    color: {muted};
    font-size: 9pt;
    padding: 0 2px;
}}

.launcher-cmds {{
    background-color: transparent;
}}

.launcher-cmd-row {{
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 6px 8px;
}}

.launcher-cmd-row:selected {{
    background-color: {accent_soft};
    border-color: {accent_dim};
}}

.launcher-cmd-title {{
    font-family: "DejaVu Sans Mono";
    font-size: 10pt;
    color: {foreground};
}}

.launcher-cmd-detail {{
    font-size: 9pt;
    color: {muted};
}}

/* Status indicators: battery, volume and the power button. */
.indicator {{
    padding: 0 6px;
    color: {foreground};
}}

.indicator-value {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    color: {foreground};
}}

#memory-button.memory-warn {{
    color: {accent};
}}

#memory-button.memory-hot {{
    color: #f7768e;
}}

.memory-proc {{
    font-family: "DejaVu Sans Mono";
    font-size: 8.5pt;
    color: {foreground};
}}

#volume-button,
#power-button {{
    padding: 3px 6px;
}}

/* Popup surface shared by volume and power. The window itself stays
   transparent so the rounded card keeps transparent corners. */
#volume-popup,
#power-popup {{
    background-color: transparent;
}}

.popup-card {{
    background-color: #0f1117;
    border: 1px solid {accent_dim};
    border-radius: 6px;
    padding: 10px;
}}

.popup-title {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    color: {accent};
}}

.popup-card button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
}}

.power-item {{
    padding: 8px 10px;
    border-radius: 8px;
}}

.power-item:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

.power-danger {{
    color: #f7768e;
}}

.popup-card scale trough {{
    background-color: rgba(255, 255, 255, 0.14);
    border-radius: 4px;
    min-height: 6px;
}}

.popup-card scale highlight {{
    background-color: {accent};
    border-radius: 4px;
}}

.popup-card scale slider {{
    background-color: #e6e8ee;
    background-image: none;
    border: none;
    box-shadow: none;
    min-width: 14px;
    min-height: 14px;
    border-radius: 7px;
}}

/* Notification toasts: one override-redirect window per toast. */
#notification-window {{
    background-color: transparent;
}}

.notification-card {{
    background-color: #151824;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 14px;
    padding: 12px 14px;
}}

.notification-card.critical {{
    border-left: 3px solid #f7768e;
}}

.notification-card button {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
    min-height: 0;
    min-width: 0;
}}

.notification-app {{
    color: {muted};
    font-size: 9pt;
    font-weight: 600;
}}

.notification-summary {{
    color: {foreground};
    font-size: 10.5pt;
    font-weight: 600;
}}

.notification-body {{
    color: {muted};
    font-size: 10pt;
}}

.notification-close {{
    padding: 0 5px;
    border-radius: 6px;
    color: {muted};
}}

.notification-close:hover {{
    background-color: rgba(255, 255, 255, 0.10);
    color: {foreground};
}}

.notification-action {{
    padding: 4px 10px;
    border-radius: 8px;
    color: {accent};
    background-color: {accent_weak};
}}

.notification-action:hover {{
    background-color: {accent_soft};
}}

/* Dim / Low-Power mode: darker bar, dimmer indicators, amber pill on the
   toggle itself. Toggled by the dim panel module or `mothctl dim`. */
#panel.dim {{
    background-color: rgba(7, 8, 11, 0.94);
    border-color: rgba(255, 255, 255, 0.05);
}}

#panel.dim #clock,
#panel.dim .indicator-value,
#panel.dim .ws-pill {{
    color: {muted};
}}

#panel.dim .panel-button:hover {{
    background-color: rgba(255, 180, 84, 0.08);
}}

#dim-button {{
    padding: 3px 6px;
}}

#dim-button.dim-on {{
    color: #0e1016;
    background-color: {accent};
}}

#dim-button.dim-on:hover {{
    background-color: {accent};
}}

/* Lock screen: one fullscreen window per monitor. */
#lockscreen {{
    background-color: transparent;
}}

.lock-surface {{
    background-image: linear-gradient(to bottom, #151821, #07080c);
}}

.lock-card {{
    padding: 28px 34px;
    border-radius: 12px;
    background-color: rgba(10, 11, 15, 0.72);
    border: 1px solid {accent_dim};
}}

.lock-brand {{
    font-family: "DejaVu Sans Mono";
    font-size: 10pt;
    color: {accent};
}}

.lock-clock {{
    font-family: "DejaVu Sans Mono";
    font-size: 44pt;
    font-weight: 300;
    color: {foreground};
}}

.lock-date {{
    font-size: 12pt;
    color: {muted};
}}

.lock-avatar {{
    color: {muted};
}}

.lock-user {{
    font-size: 11pt;
    color: {foreground};
}}

.lock-entry {{
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 6px;
    padding: 8px 10px;
    color: {foreground};
    caret-color: {accent};
    min-height: 0;
}}

.lock-entry:focus {{
    border-color: {accent};
}}

.lock-button {{
    background-image: none;
    background-color: {accent};
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    color: #0e1016;
    font-weight: 600;
    min-height: 0;
}}

.lock-button:hover {{
    background-color: #ffc470;
}}

.lock-button:disabled {{
    background-color: {accent_dim};
}}

.lock-error {{
    color: #f7768e;
    font-size: 9.5pt;
}}

.lock-hint {{
    color: {muted};
    font-size: 9pt;
}}

/* On-screen display for volume and brightness keys. */
#osd {{
    background-color: transparent;
}}

.osd-card {{
    background-color: #0f1117;
    border: 1px solid {accent_dim};
    border-radius: 10px;
    padding: 12px 16px;
}}

.osd-label {{
    font-family: "DejaVu Sans Mono";
    font-size: 10pt;
    color: {foreground};
}}

.osd-card progressbar trough {{
    background-color: rgba(255, 255, 255, 0.14);
    border: none;
    border-radius: 4px;
    min-height: 6px;
}}

.osd-card progressbar progress {{
    background-color: {accent};
    border: none;
    border-radius: 4px;
    min-height: 6px;
}}

/* Desktop icons. */
.desktop-icon {{
    background-image: none;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    box-shadow: none;
    text-shadow: none;
    padding: 6px 4px;
    min-width: 0;
    min-height: 0;
}}

.desktop-icon:hover {{
    background-color: rgba(255, 255, 255, 0.07);
}}

.desktop-icon.selected {{
    background-color: {accent_soft};
    border-color: {accent_dim};
}}

.desktop-icon-label {{
    color: {foreground};
    font-size: 9pt;
    text-shadow: 0 1px 3px rgba(0, 0, 0, 0.85);
}}

.desktop-icon-label.selected {{
    color: #ffffff;
}}

/* Desktop right-click menu. */
menu.desktop-menu {{
    background-color: #0f1117;
    border: 1px solid {accent_dim};
    border-radius: 6px;
    padding: 4px;
    color: {foreground};
}}

menu.desktop-menu menuitem {{
    padding: 6px 12px;
    border-radius: 4px;
    min-height: 0;
}}

menu.desktop-menu menuitem:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

menu.desktop-menu menuitem:disabled {{
    color: {muted};
}}

menu.desktop-menu separator {{
    background-color: rgba(255, 255, 255, 0.08);
    margin: 4px 2px;
    min-height: 1px;
}}

menu.desktop-menu arrow {{
    color: {muted};
}}

/* Launcher category chips. */
.launcher-cats {{
    background-color: transparent;
}}

.launcher-cat {{
    background-image: none;
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    box-shadow: none;
    text-shadow: none;
    color: {muted};
    border-radius: 12px;
    padding: 2px 10px;
    min-height: 0;
    font-size: 9pt;
}}

.launcher-cat:hover {{
    background-color: rgba(255, 255, 255, 0.1);
}}

.launcher-cat:checked {{
    background-color: {accent_soft};
    border-color: {accent_dim};
    color: {foreground};
}}

/* Notification centre popup. */
#notify-popup {{
    background-color: transparent;
}}

.popup-button {{
    background-image: none;
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.1);
    box-shadow: none;
    text-shadow: none;
    color: {foreground};
    border-radius: 6px;
    padding: 2px 8px;
    min-height: 0;
    font-size: 9pt;
}}

.popup-button:hover {{
    background-color: rgba(255, 255, 255, 0.12);
}}

.popup-button.dnd-on {{
    background-color: {accent};
    color: #0e1016;
}}

#notify-button.dnd-on {{
    color: #0e1016;
    background-color: {accent};
}}

#notify-button.dnd-on:hover {{
    background-color: {accent};
}}

.notify-row {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    border-radius: 6px;
    padding: 6px 6px;
    min-height: 0;
}}

.notify-row:hover {{
    background-color: rgba(255, 255, 255, 0.06);
}}

.notify-app {{
    font-family: "DejaVu Sans Mono";
    font-size: 8.5pt;
    color: {muted};
}}

.notify-time {{
    font-family: "DejaVu Sans Mono";
    font-size: 8pt;
    color: {muted};
}}

.notify-close {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {muted};
    padding: 0 4px;
    min-height: 0;
    min-width: 0;
    border-radius: 4px;
}}

.notify-close:hover {{
    background-color: rgba(255, 255, 255, 0.1);
    color: {foreground};
}}

.notify-summary {{
    color: {foreground};
    font-weight: 600;
    font-size: 9.5pt;
}}

.notify-body {{
    color: {muted};
    font-size: 9pt;
}}

/* System monitor popup. */
#system-popup {{
    background-color: transparent;
}}

.system-detail {{
    font-family: "DejaVu Sans Mono";
    font-size: 9pt;
    color: {foreground};
}}

/* Clipboard picker. */
#clipboard-popup {{
    background-color: #0f1117;
    border: 1px solid {accent_dim};
    border-radius: 6px;
}}

.clipboard-list {{
    background-color: transparent;
}}

.clipboard-list row {{
    border-radius: 4px;
}}

.clipboard-list row:selected {{
    background-color: {accent_soft};
}}

.clipboard-item {{
    padding: 8px 6px;
    color: {foreground};
    font-size: 9.5pt;
}}

.clipboard-clear {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {muted};
    padding: 2px 6px;
    min-height: 0;
}}

.clipboard-clear:hover {{
    color: {foreground};
}}

/* Workspace overview. */
#overview {{
    background-color: rgba(7, 8, 12, 0.94);
}}

.overview-title {{
    font-family: "DejaVu Sans Mono";
    font-size: 11pt;
    color: {accent};
}}

.overview-card {{
    background-color: #0f1117;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 10px;
}}

.overview-card.active {{
    border-color: {accent};
}}

.overview-ws {{
    font-family: "DejaVu Sans Mono";
    font-size: 9.5pt;
    color: {foreground};
}}

.overview-empty {{
    color: {muted};
    font-size: 9pt;
}}

.overview-window {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    padding: 4px 6px;
    border-radius: 4px;
    min-height: 0;
}}

.overview-window:hover {{
    background-color: rgba(255, 255, 255, 0.08);
}}

.overview-window label {{
    color: {foreground};
    font-size: 9pt;
}}

.overview-switch {{
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    text-shadow: none;
    color: {accent};
    padding: 4px 6px;
    min-height: 0;
    font-size: 9pt;
}}

.overview-switch:hover {{
    background-color: {accent_soft};
}}

.overview-hint {{
    color: {muted};
    font-size: 9pt;
}}
"""


def parse_colour(hex_colour: str, fallback: tuple[int, int, int] = (255, 180, 84)) -> tuple[int, int, int]:
    """Turn ``#rrggbb`` or ``#rgb`` into an ``(r, g, b)`` tuple of 0-255 ints."""
    value = (hex_colour or "").lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except (ValueError, IndexError):
        return fallback


def _rgba(hex_colour: str, alpha: float) -> str:
    red, green, blue = parse_colour(hex_colour)
    return f"rgba({red}, {green}, {blue}, {alpha})"


def build_css(theme: ThemeConfig) -> str:
    return CSS_TEMPLATE.format(
        accent=theme.accent,
        accent_dim=_rgba(theme.accent, 0.38),
        accent_soft=_rgba(theme.accent, 0.20),
        accent_weak=_rgba(theme.accent, 0.14),
        background=theme.background,
        foreground=theme.foreground,
        muted=theme.muted,
        border=theme.border,
        font_family=theme.font_family,
        font_size=theme.font_size,
    )


def install(screen, theme: ThemeConfig) -> Gtk.CssProvider:
    provider = Gtk.CssProvider()
    provider.load_from_data(build_css(theme).encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    return provider
