"""Freedesktop.org trash helpers used by the desktop icons.

``gio``/gvfs is not required: moving a file to the trash is just a rename
into ``$XDG_DATA_HOME/Trash/files`` plus a ``.trashinfo`` record, which is
what the trash specification describes and what PCManFM's trash view reads.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger(__name__)


def trash_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "Trash"


def _unique_name(files_dir: Path, info_dir: Path, name: str) -> str:
    base, ext = os.path.splitext(name)
    candidate = name
    counter = 1
    while (files_dir / candidate).exists() or (
        info_dir / f"{candidate}.trashinfo"
    ).exists():
        counter += 1
        candidate = f"{base}.{counter}{ext}" if ext else f"{name}.{counter}"
    return candidate


def trash_path(path: str | os.PathLike) -> bool:
    """Move ``path`` into the trash; returns False when it could not be moved."""
    src = Path(path).expanduser()
    try:
        src = src.resolve() if not src.is_symlink() else src.absolute()
    except OSError:
        src = src.absolute()
    if not src.exists() and not src.is_symlink():
        return False

    root = trash_dir()
    files_dir = root / "files"
    info_dir = root / "info"
    try:
        files_dir.mkdir(parents=True, exist_ok=True)
        info_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        log.exception("cannot create trash directories in %s", root)
        return False

    name = _unique_name(files_dir, info_dir, src.name)
    info_path = info_dir / f"{name}.trashinfo"
    try:
        with open(info_path, "x", encoding="utf-8") as handle:
            handle.write("[Trash Info]\n")
            handle.write(f"Path={quote(str(src), safe='/')}\n")
            handle.write(f"DeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
        target = files_dir / name
        try:
            os.rename(src, target)
        except OSError:
            shutil.move(str(src), str(target))
        return True
    except OSError:
        log.exception("could not move %s to the trash", src)
        try:
            info_path.unlink()
        except OSError:
            pass
        return False
