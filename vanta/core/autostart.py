"""Start VANTA with Windows: one HKCU Run value, no admin rights.

The Settings toggle is a convenience, not a service: it writes a single
string value under HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
and reads it back. No admin prompt, no scheduled task, no Start-menu
shortcut is touched. The command quotes the installed exe (or the running
interpreter in a source checkout) and passes `--background`, so the app
opens minimized instead of popping a window over the game.
"""
from __future__ import annotations

import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "VANTA"


def launch_command(exe: str | None = None) -> str:
    """The Run value: the target exe, quoted, started in the background."""
    target = str(exe or sys.executable or "").strip().strip('"')
    return '"%s" --background' % target


def _winreg_backend():
    """A small read/write/delete view of the one Run value, or None."""
    try:
        import winreg
    except ImportError:
        return None

    class _Backend:
        def read(self):
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ
                ) as key:
                    value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
            except OSError:
                return None
            return value if isinstance(value, str) else None

        def write(self, value: str):
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, value)

        def delete(self):
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
                ) as key:
                    winreg.DeleteValue(key, VALUE_NAME)
            except OSError:
                return

    return _Backend()


def _current(backend):
    try:
        return (backend.read() or "").strip()
    except OSError:
        return ""


def is_enabled(backend=None) -> bool:
    """True when VANTA has a Run value right now."""
    backend = _winreg_backend() if backend is None else backend
    if not backend:
        return False
    return bool(_current(backend))


def set_enabled(on: bool, backend=None, exe: str | None = None) -> bool:
    """Write or remove the Run value.

    Returns True only when the registry reads back the requested state, so a
    blocked write (policy, permissions) never leaves the toggle claiming a
    start-with-Windows that is not there.
    """
    backend = _winreg_backend() if backend is None else backend
    if not backend:
        return False
    try:
        if on:
            backend.write(launch_command(exe))
        else:
            backend.delete()
    except OSError:
        return False
    current = _current(backend)
    return bool(current) if on else not current
