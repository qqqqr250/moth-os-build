"""Configuration: dataclass defaults, a TOML file, and first-run bootstrap.

Python 3.11+ ships ``tomllib``, so reading needs no dependency. We write the
default file by hand rather than pulling in a TOML writer.
"""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, field, is_dataclass
from pathlib import Path

log = logging.getLogger(__name__)

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
DEFAULT_PATH = CONFIG_HOME / "deshell" / "config.toml"


@dataclass
class PanelConfig:
    position: str = "top"  # "top" or "bottom"
    height: int = 34
    margin: int = 0  # outer gap; 0 means edge to edge
    # 2 added the memory indicator; 3 added the dim / low-power toggle;
    # 4 added the system monitor and the notification centre;
    # 5 added the network indicator
    modules_version: int = 5
    left: list[str] = field(default_factory=lambda: ["launcher", "workspaces"])
    center: list[str] = field(default_factory=lambda: ["tasklist"])
    right: list[str] = field(
        default_factory=lambda: [
            "volume",
            "memory",
            "dim",
            "system",
            "net",
            "battery",
            "tray",
            "notify",
            "clock",
            "power",
        ]
    )


@dataclass
class ThemeConfig:
    # MOTH night palette: charcoal backdrop, moon-white text and a
    # fluorescent amber lamp accent.
    accent: str = "#ffb454"
    background: str = "rgba(10, 11, 15, 0.88)"
    foreground: str = "#e6e8ee"
    muted: str = "#8b93a7"
    border: str = "rgba(255, 180, 84, 0.16)"
    font_family: str = "Sans"
    font_size: str = "10.5pt"
    # XSETTINGS values applied to every GTK application in the session, so
    # the desktop and the apps share one dark theme, icon set and font.
    gtk_theme: str = "Adwaita"
    prefer_dark: bool = True
    icon_theme: str = "Adwaita"
    gtk_font: str = "Sans 10"


@dataclass
class LauncherConfig:
    hotkey: str = "<Super>space"
    width: int = 720
    height: int = 520


@dataclass
class DesktopConfig:
    wallpaper: str = ""  # empty means the generated gradient
    top_color: str = "#151821"
    bottom_color: str = "#07080c"
    # Icons on the desktop: the Desktop folder plus Home and Trash.
    icons: bool = True
    icon_size: int = 48
    show_home: bool = True
    show_trash: bool = True


@dataclass
class LockConfig:
    enabled: bool = True
    idle_minutes: int = 10  # 0 disables locking after idle time
    show_clock: bool = True


@dataclass
class HotkeysConfig:
    # Empty string disables a binding.
    lock: str = "<Super>l"
    terminal: str = "<Super>Return"
    files: str = "<Super>e"
    show_desktop: str = "<Super>d"
    screenshot: str = "Print"
    volume_up: str = "XF86AudioRaiseVolume"
    volume_down: str = "XF86AudioLowerVolume"
    mute: str = "XF86AudioMute"
    brightness_up: str = "XF86MonBrightnessUp"
    brightness_down: str = "XF86MonBrightnessDown"
    screenshot_region: str = "<Shift>Print"
    screenshot_delay: str = "<Ctrl>Print"
    overview: str = "<Super>w"
    clipboard: str = "<Super>v"
    tile_left: str = "<Super>Left"
    tile_right: str = "<Super>Right"
    tile_maximize: str = "<Super>Up"
    tile_minimize: str = "<Super>Down"
    workspace_left: str = "<Super><Shift>Left"
    workspace_right: str = "<Super><Shift>Right"


@dataclass
class SessionConfig:
    autostart: bool = True  # launch XDG autostart applications


@dataclass
class PowerConfig:
    # Turn the display off (DPMS) after this many idle minutes; 0 disables.
    dpms_minutes: int = 5


@dataclass
class ScreenshotConfig:
    delay_seconds: int = 3  # used by the delayed screenshot hotkey
    copy_to_clipboard: bool = True


@dataclass
class NotificationsConfig:
    enabled: bool = True
    timeout: int = 6000  # milliseconds used when the client sends -1
    max_visible: int = 3
    history: int = 50  # entries kept in the notification centre


@dataclass
class ShellConfig:
    panel: PanelConfig = field(default_factory=PanelConfig)
    theme: ThemeConfig = field(default_factory=ThemeConfig)
    launcher: LauncherConfig = field(default_factory=LauncherConfig)
    desktop: DesktopConfig = field(default_factory=DesktopConfig)
    lock: LockConfig = field(default_factory=LockConfig)
    hotkeys: HotkeysConfig = field(default_factory=HotkeysConfig)
    session: SessionConfig = field(default_factory=SessionConfig)
    power: PowerConfig = field(default_factory=PowerConfig)
    screenshot: ScreenshotConfig = field(default_factory=ScreenshotConfig)
    notifications: NotificationsConfig = field(
        default_factory=NotificationsConfig
    )


DEFAULT_TOML = """\
# deshell configuration (MOTH OS)
# Rewritten with defaults on first run; edits are picked up on restart.

[panel]
position = "top"      # "top" or "bottom"
height = 34
margin = 0
modules_version = 5
left = ["launcher", "workspaces"]
center = ["tasklist"]
right = ["volume", "memory", "dim", "system", "net", "battery", "tray", "notify", "clock", "power"]

[theme]
accent = "#ffb454"
background = "rgba(10, 11, 15, 0.88)"
foreground = "#e6e8ee"
muted = "#8b93a7"
border = "rgba(255, 180, 84, 0.16)"
font_family = "Sans"
font_size = "10.5pt"
# Applied to GTK applications through XSETTINGS. prefer_dark publishes the
# dark variant of gtk_theme (for example Adwaita:dark).
gtk_theme = "Adwaita"
prefer_dark = true
icon_theme = "Adwaita"
gtk_font = "Sans 10"

[launcher]
hotkey = "<Super>space"
width = 720
height = 520

[desktop]
# Leave empty to use the generated gradient.
wallpaper = ""
top_color = "#151821"
bottom_color = "#07080c"
icons = true
icon_size = 48
show_home = true
show_trash = true

[lock]
enabled = true
idle_minutes = 10     # lock after this many idle minutes; 0 disables
show_clock = true

[hotkeys]
# Empty string disables a binding. Media keys are bare keysym names.
lock = "<Super>l"
terminal = "<Super>Return"
files = "<Super>e"
show_desktop = "<Super>d"
screenshot = "Print"
volume_up = "XF86AudioRaiseVolume"
volume_down = "XF86AudioLowerVolume"
mute = "XF86AudioMute"
brightness_up = "XF86MonBrightnessUp"
brightness_down = "XF86MonBrightnessDown"
screenshot_region = "<Shift>Print"
screenshot_delay = "<Ctrl>Print"
overview = "<Super>w"
clipboard = "<Super>v"
tile_left = "<Super>Left"
tile_right = "<Super>Right"
tile_maximize = "<Super>Up"
tile_minimize = "<Super>Down"
workspace_left = "<Super><Shift>Left"
workspace_right = "<Super><Shift>Right"

[session]
autostart = true

[power]
dpms_minutes = 5      # turn the display off after this many idle minutes; 0 disables

[screenshot]
delay_seconds = 3     # used by the delayed screenshot hotkey
copy_to_clipboard = true

[notifications]
enabled = true
timeout = 6000        # ms used when a client asks for the server default
max_visible = 3
history = 50          # entries kept in the notification centre
"""


def _merge(obj, data: dict, prefix: str = "") -> None:
    for key, value in data.items():
        if not hasattr(obj, key):
            log.warning("unknown config key %s%s", prefix, key)
            continue
        current = getattr(obj, key)
        if is_dataclass(current) and isinstance(value, dict):
            _merge(current, value, f"{prefix}{key}.")
        elif isinstance(value, list):
            setattr(obj, key, [str(item) for item in value])
        else:
            setattr(obj, key, value)


def _validate(cfg: ShellConfig) -> None:
    panel = cfg.panel
    if panel.position not in ("top", "bottom"):
        log.warning("panel.position %r is invalid, using 'top'", panel.position)
        panel.position = "top"
    panel.height = max(24, min(96, int(panel.height)))
    panel.margin = max(0, int(panel.margin))
    cfg.launcher.width = max(360, int(cfg.launcher.width))
    cfg.launcher.height = max(240, int(cfg.launcher.height))
    cfg.desktop.icon_size = max(24, min(128, int(cfg.desktop.icon_size)))
    cfg.lock.idle_minutes = max(0, int(cfg.lock.idle_minutes))
    cfg.power.dpms_minutes = max(0, int(cfg.power.dpms_minutes))
    cfg.screenshot.delay_seconds = max(0, min(60, int(cfg.screenshot.delay_seconds)))
    cfg.notifications.timeout = max(0, int(cfg.notifications.timeout))
    cfg.notifications.max_visible = max(1, int(cfg.notifications.max_visible))
    cfg.notifications.history = max(0, min(500, int(cfg.notifications.history)))


def load_config(path: str | os.PathLike | None = None) -> ShellConfig:
    """Load config, writing defaults when no file exists yet."""
    target = Path(path) if path else DEFAULT_PATH
    cfg = ShellConfig()
    loaded: dict = {}
    old_panel = False
    old_dim = False
    old_system = False
    old_net = False

    if target.exists():
        try:
            with target.open("rb") as fh:
                loaded = tomllib.load(fh)
            panel_data = loaded.get("panel")
            version = (
                panel_data.get("modules_version", 1)
                if isinstance(panel_data, dict)
                else 3
            )
            old_panel = isinstance(panel_data, dict) and (
                not isinstance(version, int) or version < 2
            )
            old_dim = isinstance(panel_data, dict) and (
                not isinstance(version, int) or version < 3
            )
            old_system = isinstance(panel_data, dict) and (
                not isinstance(version, int) or version < 4
            )
            old_net = isinstance(panel_data, dict) and (
                not isinstance(version, int) or version < 5
            )
            _merge(cfg, loaded)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            log.error("could not read %s: %s (using defaults)", target, exc)
    else:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(DEFAULT_TOML, encoding="utf-8")
            log.info("wrote default config to %s", target)
        except OSError as exc:
            log.warning("could not write default config to %s: %s", target, exc)

    # Configs written before 12.5.0 have no memory indicator on the right side.
    # Add it once, next to volume/battery, without forcing it back later.
    if old_panel and "memory" not in cfg.panel.right:
        right = list(cfg.panel.right)
        position = right.index("volume") + 1 if "volume" in right else len(right)
        right.insert(position, "memory")
        cfg.panel.right = right
    # Configs written before MOTH 13.0 have no dim / low-power toggle.
    # Add it once, after memory (or volume), without forcing it back later.
    if old_dim and "dim" not in cfg.panel.right:
        right = list(cfg.panel.right)
        if "memory" in right:
            position = right.index("memory") + 1
        elif "volume" in right:
            position = right.index("volume") + 1
        else:
            position = len(right)
        right.insert(position, "dim")
        cfg.panel.right = right
    # Configs written before this release have neither the system monitor
    # nor the notification centre on the panel. Add them once.
    if old_system:
        right = list(cfg.panel.right)
        for name, after in (("system", "dim"), ("notify", "tray")):
            if name in right:
                continue
            if after in right:
                right.insert(right.index(after) + 1, name)
            elif "memory" in right:
                right.insert(right.index("memory") + 1, name)
            else:
                right.append(name)
        cfg.panel.right = right
    # Configs from before this release have no network indicator. Add it once
    # after the system monitor (or the nearest right-side anchor).
    if old_net and "net" not in cfg.panel.right:
        right = list(cfg.panel.right)
        anchor = next(
            (name for name in ("system", "dim", "memory", "volume") if name in right),
            None,
        )
        if anchor is None:
            right.append("net")
        else:
            right.insert(right.index(anchor) + 1, "net")
        cfg.panel.right = right
    cfg.panel.modules_version = 5

    _validate(cfg)
    return cfg
