"""XDG autostart for the deshell session.

A desktop environment starts the applications in ``/etc/xdg/autostart`` and
``~/.config/autostart`` when the session begins. This module reads those
``.desktop`` files, applies the usual enable/disable rules (``Hidden``,
``OnlyShowIn``, ``NotShowIn``, ``TryExec``, ``X-GNOME-Autostart-enabled``),
lets user files override system ones of the same name, expands the Exec
field codes and spawns the applications detached from the shell.
"""

from __future__ import annotations

import configparser
import logging
import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SYSTEM_DIRS = ("/etc/xdg/autostart",)
DESKTOP = "deshell"

_DROP_CODES = ("%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%v", "%m")


@dataclass
class AutostartEntry:
    path: Path
    name: str
    exec_line: str
    icon: str = ""
    delay: int = 0


def parse_desktop_file(path: str | os.PathLike) -> dict[str, str] | None:
    """Return the ``[Desktop Entry]`` group of a .desktop file (lower-case keys)."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            parser.read_file(handle)
    except (OSError, configparser.Error):
        return None
    if not parser.has_section("Desktop Entry"):
        return None
    try:
        return {key: value for key, value in parser.items("Desktop Entry")}
    except configparser.Error:
        return None


def _split_list(value: str) -> list[str]:
    return [part for part in value.replace(";", " ").split() if part]


def expand_exec(
    exec_line: str, name: str = "", icon: str = "", path: str = ""
) -> list[str]:
    """Expand the desktop-entry Exec field codes into an argv list."""
    try:
        parts = shlex.split(exec_line)
    except ValueError:
        parts = exec_line.split()
    argv: list[str] = []
    for part in parts:
        if part == "%i":
            if icon:
                argv.extend(["--icon", icon])
            continue
        if part in _DROP_CODES:
            continue
        if "%" in part:
            part = part.replace("%c", name).replace("%k", path).replace("%%", "%")
            for code in _DROP_CODES + ("%i",):
                part = part.replace(code, "")
        if part:
            argv.append(part)
    return argv


def _is_enabled(data: dict[str, str], desktop: str = DESKTOP) -> bool:
    if data.get("type", "Application").strip().lower() != "application":
        return False
    if data.get("hidden", "false").strip().lower() == "true":
        return False
    if data.get("x-gnome-autostart-enabled", "true").strip().lower() in (
        "false",
        "0",
        "no",
    ):
        return False
    only = _split_list(data.get("onlyshowin", ""))
    if only and desktop not in only:
        return False
    not_in = _split_list(data.get("notshowin", ""))
    if not_in and desktop in not_in:
        return False
    try_exec = data.get("tryexec", "").strip()
    if try_exec and shutil.which(try_exec) is None:
        return False
    if not data.get("exec", "").strip():
        return False
    return True


def iter_entries(
    user_dir: str | os.PathLike | None = None,
    system_dirs: tuple[str, ...] | list[str] | None = None,
    desktop: str = DESKTOP,
    skip: tuple[str, ...] | list[str] = (),
) -> list[AutostartEntry]:
    """Enabled autostart entries; a user file hides a system file of the same name."""
    if user_dir is None:
        base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
        user_dir = Path(base) / "autostart"
    dirs = [Path(user_dir)] + [Path(d) for d in (system_dirs or SYSTEM_DIRS)]
    skip_names = set(skip)

    chosen: dict[str, tuple[Path, dict[str, str]]] = {}
    for directory in dirs:
        if not directory.is_dir():
            continue
        try:
            files = sorted(directory.glob("*.desktop"))
        except OSError:
            continue
        for path in files:
            if path.name in chosen:
                continue  # an earlier directory (the user's) already decided
            data = parse_desktop_file(path)
            if data is None:
                continue
            chosen[path.name] = (path, data)

    entries: list[AutostartEntry] = []
    for filename in sorted(chosen):
        if filename in skip_names:
            continue
        path, data = chosen[filename]
        if not _is_enabled(data, desktop):
            continue
        try:
            delay = max(0, int(float(data.get("x-gnome-autostart-delay", "0") or 0)))
        except ValueError:
            delay = 0
        entries.append(
            AutostartEntry(
                path=path,
                name=data.get("name", path.stem).strip() or path.stem,
                exec_line=data["exec"].strip(),
                icon=data.get("icon", "").strip(),
                delay=delay,
            )
        )
    return entries


def launch_entries(
    entries: list[AutostartEntry],
    env: dict[str, str] | None = None,
    spawn=subprocess.Popen,
) -> list[str]:
    """Start each entry detached; returns the names that were spawned."""
    started: list[str] = []
    for entry in entries:
        argv = expand_exec(
            entry.exec_line, name=entry.name, icon=entry.icon, path=str(entry.path)
        )
        if not argv:
            continue
        try:
            spawn(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=env,
                cwd=str(Path.home()),
            )
            started.append(entry.name)
        except OSError:
            log.warning("autostart: could not launch %s (%s)", entry.name, argv[0])
    return started
