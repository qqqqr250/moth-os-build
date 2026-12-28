"""Notification centre state: history, Do Not Disturb and actions.

The D-Bus daemon (:class:`notifications.NotificationServer`) hands every
incoming notification to :meth:`NotificationCenter.add`; the shell then
decides whether a toast is shown (not while Do Not Disturb or the lock screen
is active). Entries stay in the history until the user clears or dismisses
them, and closing one tells the sending application via ``NotificationClosed``.
"""

from __future__ import annotations

import logging

from . import dnd
from .notifications import REASON_CLOSED

log = logging.getLogger(__name__)


class NotificationCenter:
    def __init__(self, limit: int = 50) -> None:
        self.limit = max(0, int(limit))
        self.entries: list = []  # newest first
        self.on_close = None  # Callable[[int, int], None] -> server.close
        self.on_action = None  # Callable[[int, str], None] -> server.invoke_action
        self._listeners: list = []

    # -- listeners -----------------------------------------------------

    def add_listener(self, callback) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _changed(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                log.exception("notification centre listener failed")

    # -- history -------------------------------------------------------

    def add(self, notification) -> None:
        if self.limit <= 0:
            return
        self.entries = [n for n in self.entries if n.id != notification.id]
        self.entries.insert(0, notification)
        while len(self.entries) > self.limit:
            dropped = self.entries.pop()
            self._notify_close(dropped.id)
        self._changed()

    def find(self, nid: int):
        return next((n for n in self.entries if n.id == nid), None)

    def remove(self, nid: int) -> None:
        before = len(self.entries)
        self.entries = [n for n in self.entries if n.id != nid]
        if len(self.entries) != before:
            self._changed()

    def dismiss(self, nid: int) -> None:
        """Remove an entry and tell its application it was closed."""
        self.remove(nid)
        self._notify_close(nid)

    def clear(self) -> None:
        entries = list(self.entries)
        self.entries = []
        for entry in entries:
            self._notify_close(entry.id)
        self._changed()

    def activate(self, nid: int) -> None:
        """Invoke the default action of an entry (if it has one) and drop it."""
        entry = self.find(nid)
        if entry is None:
            return
        if self.on_action is not None and entry.actions:
            key = "default" if entry.default_action else entry.actions[0][0]
            try:
                self.on_action(nid, key)
            except Exception:
                log.exception("notification action failed")
        else:
            self.dismiss(nid)
            return
        self.remove(nid)

    def _notify_close(self, nid: int) -> None:
        if self.on_close is None:
            return
        try:
            self.on_close(nid, REASON_CLOSED)
        except Exception:
            log.exception("could not close notification %s", nid)

    # -- Do Not Disturb ------------------------------------------------

    @staticmethod
    def dnd_enabled() -> bool:
        return dnd.is_dnd()
