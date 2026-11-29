"""Type the words straight into the box as you speak (instead of the bubble).

While the key is held, the live preview re-reads the take every fraction of a
second. A word is typed once two previews in a row agree on it (and it isn't
the newest word, which is still changing). On release, the accurate final pass
is compared with what was typed: only the differing tail is backspaced and
retyped, usually zero to three words.

Safety rules:
  * Words are typed only into the app that was in front when you started. If
    you switch apps mid-take, live typing stops, nothing is backspaced, and the
    final text goes on the clipboard instead.
  * Earlier words the model later revises are left for the final pass to fix.

macOS only for now: on Windows/Linux the default hotkey is Right Ctrl, and
typing while Ctrl is physically held would fire Ctrl+letter shortcuts.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Optional

# Marks Yap's own synthetic key events, so Yap's hotkey tap ignores them.
EVENT_TAG = 0x59415021   # "YAP!"
_MAC_VK_DELETE = 51      # kVK_Delete (backspace)
_CHUNK = 16              # UTF-16 units per synthetic key event


def stable_prefix(prev: list[str], cur: list[str], hold_back: int = 1) -> list[str]:
    """Words two consecutive previews agree on, minus the newest `hold_back`."""
    n = 0
    for a, b in zip(prev, cur):
        if a != b:
            break
        n += 1
    return cur[:max(0, min(n, len(cur) - hold_back))]


def common_prefix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


class LiveTyper:
    """One per take. `keys` needs .type(str) and .backspace(n);
    `same_target()` says whether the starting app is still in front."""

    def __init__(self, keys, same_target: Callable[[], bool] = lambda: True):
        self.keys = keys
        self.same_target = same_target
        self.typed = ""          # exactly what we've typed into the box this take
        self.moved = False       # focus left the starting app
        self.fixed = 0           # characters backspaced at the end (for the log)
        self._prev: list[str] = []
        self._lock = threading.Lock()

    def update(self, preview: str) -> None:
        """Feed one live preview (already polished). Types newly settled words."""
        with self._lock:
            if self.moved or not preview or preview.startswith("…"):
                return   # windowed preview: earlier words aren't in it any more
            words = preview.split()
            stable = stable_prefix(self._prev, words)
            self._prev = words
            if not stable:
                return
            target = " ".join(stable) + " "
            if not target.startswith(self.typed):
                return   # the model revised a word we already typed: final fixes it
            add = target[len(self.typed):]
            if not add:
                return
            if not self.same_target():
                self.moved = True
                return
            self.keys.type(add)
            self.typed = target

    def finish(self, final: str) -> str:
        """Make the box say exactly `final`. Returns:
          "done"   - handled here (only the differing tail was retyped)
          "inject" - nothing was typed yet: caller should paste as usual
          "moved"  - you switched apps mid-take: caller should not touch the
                     box (put the text on the clipboard instead)"""
        with self._lock:
            if not self.typed:
                return "inject"
            if self.moved or not self.same_target():
                self.moved = True
                return "moved"
            keep = common_prefix_len(self.typed, final)
            self.fixed = len(self.typed) - keep
            if self.fixed:
                self.keys.backspace(self.fixed)
            if final[keep:]:
                self.keys.type(final[keep:])
            self.typed = final
            return "done"


class MacKeys:
    """Types via Quartz Unicode key events: no clipboard, and no Text Input
    Source lookups (which abort the process when two threads make them). Every
    event has its modifier flags cleared, because you're still holding the
    hotkey (Right Option) while words are typed: Option+Delete would delete a
    whole word, Option+letters would type symbols."""

    def __init__(self):
        import Quartz

        self._Q = Quartz
        self._src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)

    def _post(self, ev) -> None:
        Q = self._Q
        Q.CGEventSetFlags(ev, 0)
        Q.CGEventSetIntegerValueField(ev, Q.kCGEventSourceUserData, EVENT_TAG)
        Q.CGEventPost(Q.kCGHIDEventTap, ev)

    def type(self, text: str) -> None:
        Q = self._Q
        i = 0
        while i < len(text):
            chunk = text[i:i + _CHUNK]
            if chunk and 0xD800 <= ord(chunk[-1]) <= 0xDBFF:   # don't split a pair
                chunk = chunk[:-1]
            n16 = len(chunk.encode("utf-16-le")) // 2
            for down in (True, False):
                ev = Q.CGEventCreateKeyboardEvent(self._src, 0, down)
                Q.CGEventKeyboardSetUnicodeString(ev, n16, chunk)
                self._post(ev)
            i += len(chunk)
            time.sleep(0.002)   # let slow (Electron) apps keep up

    def backspace(self, n: int) -> None:
        Q = self._Q
        for k in range(n):
            for down in (True, False):
                self._post(Q.CGEventCreateKeyboardEvent(self._src, _MAC_VK_DELETE, down))
            if k % 8 == 7:
                time.sleep(0.002)


def front_pid() -> Optional[int]:
    try:
        from AppKit import NSWorkspace

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(app.processIdentifier()) if app is not None else None
    except Exception:
        return None


def supported() -> bool:
    return sys.platform == "darwin"


def new_typer() -> Optional[LiveTyper]:
    """A typer bound to the app in front right now, or None if unavailable."""
    if not supported():
        return None
    try:
        keys = MacKeys()
    except Exception:
        return None
    pid = front_pid()
    return LiveTyper(keys, same_target=lambda: pid is None or front_pid() == pid)
