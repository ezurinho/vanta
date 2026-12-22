"""Panic key: one global shortcut that stops the bot from any window.

A live run plays in a hidden child process while the user watches the
emulator. The Stop button is in VANTA's window, so it is out of reach when
another window has focus. This module registers one system-wide hotkey
(Windows `RegisterHotKey`) and calls back when it is pressed. The callback
writes the stop file and flags the window, so the session stops even when
the window is minimised or behind the game.

The parsing and the labels are pure and tested on every platform. The
listener only runs on Windows; on another system it reports that it is not
available and never raises.
"""
from __future__ import annotations

import os
import tempfile
import threading

# The one chord the app registers. Ctrl+Alt+S is not used by Windows or by
# the common apps, and it is easy to hit with one hand while playing.
PANIC_KEY = "ctrl+alt+s"

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}

_KEYS = {
    "space": 0x20,
    "pause": 0x13,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
}
for _letter in "abcdefghijklmnopqrstuvwxyz":
    _KEYS[_letter] = ord(_letter.upper())
for _digit in "0123456789":
    _KEYS[_digit] = ord(_digit)
for _index in range(1, 13):
    _KEYS["f%d" % _index] = 0x6F + _index
_KEY_NAMES = {vk: name for name, vk in _KEYS.items()}
del _letter, _digit, _index


def parse(text):
    """Return `(modifier mask, virtual key)` for a hotkey, or None.

    A bare letter, digit or named key is refused: a global hotkey without a
    modifier would steal that key from every window. A function key alone
    is allowed.
    """
    if not isinstance(text, str):
        return None
    parts = [part.strip().lower() for part in text.split("+")]
    if not parts or any(not part for part in parts):
        return None
    mods = 0
    key = None
    for part in parts:
        if part in _MODIFIERS:
            mods |= _MODIFIERS[part]
        elif part in _KEYS and key is None:
            key = _KEYS[part]
        else:
            return None
    if key is None:
        return None
    if mods == 0 and not (0x70 <= key <= 0x7B):
        return None
    return mods, key


def normalise(text):
    """The canonical lowercase chord, or empty when the text is not one."""
    parsed = parse(text)
    if parsed is None:
        return ""
    mods, vk = parsed
    names = []
    for name, bit in (("ctrl", MOD_CONTROL), ("alt", MOD_ALT),
                      ("shift", MOD_SHIFT), ("win", MOD_WIN)):
        if mods & bit:
            names.append(name)
    names.append(_KEY_NAMES[vk])
    return "+".join(names)


def label(text):
    """The words a keycap prints: `Ctrl+Alt+S`, `F8`, or empty."""
    key = normalise(text)
    if not key:
        return ""
    names = []
    for part in key.split("+"):
        if part == "ctrl":
            names.append("Ctrl")
        elif part == "alt":
            names.append("Alt")
        elif part == "shift":
            names.append("Shift")
        elif part == "win":
            names.append("Win")
        elif len(part) == 1:
            names.append(part.upper())
        elif part.startswith("f") and part[1:].isdigit():
            names.append(part.upper())
        else:
            names.append(part.capitalize())
    return "+".join(names)


def stop_file():
    """The same file the live engine watches for a stop request."""
    return os.path.join(tempfile.gettempdir(), "vanta.stop")


def write_stop_file(path=None):
    """Ask any running live engine to stop. Never raises."""
    target = path or stop_file()
    try:
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("stop\n")
        return True
    except OSError:
        return False


def clear_stop_file(path=None):
    """Remove a stop request the engine did not read. Never raises."""
    target = path or stop_file()
    try:
        os.remove(target)
        return True
    except OSError:
        return False


class _WindowsBackend:
    """`RegisterHotKey` on a thread with its own message queue."""

    HOTKEY_ID = 0x5641
    WM_HOTKEY = 0x0312
    WM_QUIT = 0x0012
    MOD_NOREPEAT = 0x4000

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        self._wintypes = wintypes
        self.user32 = ctypes.windll.user32
        self.kernel32 = ctypes.windll.kernel32
        self.user32.RegisterHotKey.argtypes = [
            wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user32.RegisterHotKey.restype = wintypes.BOOL
        self.user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.UnregisterHotKey.restype = wintypes.BOOL
        self.user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND,
            wintypes.UINT, wintypes.UINT]
        self.user32.GetMessageW.restype = ctypes.c_int
        self.user32.PostThreadMessageW.argtypes = [
            wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.user32.PostThreadMessageW.restype = wintypes.BOOL
        self.kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        self._thread_id = 0

    def register(self, mods, vk):
        self._thread_id = int(self.kernel32.GetCurrentThreadId())
        return bool(self.user32.RegisterHotKey(
            None, self.HOTKEY_ID, mods | self.MOD_NOREPEAT, vk))

    def loop(self, on_hotkey):
        msg = self._wintypes.MSG()
        while True:
            got = self.user32.GetMessageW(self._ctypes.byref(msg), None, 0, 0)
            if got <= 0:
                break
            if msg.message == self.WM_HOTKEY:
                on_hotkey()

    def wake(self):
        if self._thread_id:
            self.user32.PostThreadMessageW(
                self._thread_id, self.WM_QUIT, 0, 0)

    def unregister(self):
        self.user32.UnregisterHotKey(None, self.HOTKEY_ID)


def default_backend():
    """The real backend on Windows, None everywhere else."""
    if os.name != "nt":
        return None
    try:
        return _WindowsBackend()
    except Exception:
        return None


_DEFAULT_BACKEND = object()


class PanicListener:
    """One system-wide hotkey on a small message loop thread.

    `start` returns True only when the key was really registered. A key that
    another app already owns comes back False with `error` set, so the
    window can say so in the log instead of pretending the key works.
    """

    def __init__(self, key, callback, backend=_DEFAULT_BACKEND):
        self.key = normalise(key)
        self.callback = callback
        self.backend = (default_backend() if backend is _DEFAULT_BACKEND
                        else backend)
        self.error = ""
        self.running = False
        self._thread = None
        self._ready = threading.Event()

    def start(self):
        if not self.key:
            self.error = "no key"
            return False
        if self.backend is None:
            self.error = "not available on this system"
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        parsed = parse(self.key)
        if parsed is None:
            self.error = "bad key"
            return False
        mods, vk = parsed
        self.error = ""
        self._ready.clear()
        self._thread = threading.Thread(
            target=self._run, args=(mods, vk), name="vanta-panic", daemon=True)
        self._thread.start()
        self._ready.wait(1.0)
        return self.running

    def _run(self, mods, vk):
        try:
            ok = self.backend.register(mods, vk)
        except Exception as exc:
            self.error = str(exc) or "register failed"
            self._ready.set()
            return
        if not ok:
            self.error = "key is used by another app"
            self._ready.set()
            return
        self.running = True
        self._ready.set()
        try:
            self.backend.loop(self._fire)
        except Exception as exc:
            self.error = str(exc) or "listener failed"
        finally:
            self.running = False
            try:
                self.backend.unregister()
            except Exception:
                pass

    def _fire(self):
        try:
            self.callback()
        except Exception:
            pass

    def stop(self):
        thread = self._thread
        if thread is not None and thread.is_alive():
            try:
                if self.backend is not None:
                    self.backend.wake()
            except Exception:
                pass
            thread.join(1.0)
        self._thread = None
        self.running = False
