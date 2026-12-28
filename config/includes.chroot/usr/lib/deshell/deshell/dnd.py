"""Do Not Disturb flag (pure Python, no GTK).

Same file-flag pattern as :mod:`lowpower`: the state lives in
``$XDG_CONFIG_HOME/deshell/dnd`` (``~/.config/deshell/dnd``), and
``DESHELL_DND_FILE`` overrides the path for tests. While the flag is on,
notifications are recorded in the notification centre but no toasts pop up.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

ON_VALUES = frozenset({"on", "1", "true", "yes"})


def dnd_path() -> Path:
    override = os.environ.get("DESHELL_DND_FILE")
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "deshell" / "dnd"
    home = os.environ.get("HOME")
    root = Path(home) if home else Path.home()
    return root / ".config" / "deshell" / "dnd"


def parse_flag(text: str) -> bool:
    return text.strip().lower() in ON_VALUES


def is_dnd() -> bool:
    try:
        return parse_flag(dnd_path().read_text(encoding="utf-8"))
    except OSError:
        return False


def set_dnd(on: bool) -> bool:
    path = dnd_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
        tmp.write_text("on\n" if on else "off\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("could not write dnd flag %s: %s", path, exc)
    return bool(on)


def toggle_dnd() -> bool:
    return set_dnd(not is_dnd())
