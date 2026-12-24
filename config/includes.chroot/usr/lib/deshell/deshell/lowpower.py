"""Shared Dim / Low-Power mode flag (pure Python, no GTK).

The flag lives in ``$XDG_CONFIG_HOME/moth/dim`` (falling back to
``~/.config/moth/dim``) and ``MOTH_DIM_FILE`` overrides the path. The Rust
``mothctl dim`` command reads and writes the same file, so the panel toggle,
the launcher palette (``>dim``) and the terminal all agree on one state.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

ON_VALUES = frozenset({"on", "1", "true", "yes"})


def dim_path() -> Path:
    override = os.environ.get("MOTH_DIM_FILE")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "moth" / "dim"
    home = os.environ.get("HOME")
    root = Path(home) if home else Path.home()
    return root / ".config" / "moth" / "dim"


def parse_dim_flag(text: str) -> bool:
    return text.strip().lower() in ON_VALUES


def is_dim() -> bool:
    try:
        return parse_dim_flag(dim_path().read_text(encoding="utf-8"))
    except OSError:
        return False


def set_dim(on: bool) -> bool:
    """Write the flag atomically. Returns the state the caller should show."""
    path = dim_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        tmp.write_text("on\n" if on else "off\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("could not write dim flag %s: %s", path, exc)
    return bool(on)


def toggle_dim() -> bool:
    return set_dim(not is_dim())
